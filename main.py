"""
pdf_booklet_gui.py

Interface graphique (Tkinter) pour creer un livret A5 (imposition booklet)
a partir d'un PDF.
"""

import threading
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

from PIL import Image, ImageOps, ImageTk
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import RectangleObject


# ---------------------------------------------------------------------------
# DIAPOS "Comment ca marche" : modifiez le texte et les images ici.
# "image" : nom d'un fichier image (PNG, JPG, GIF) place a cote du script (ou None).
# Ajoutez ou retirez des blocs { ... } pour changer le nombre de diapos.
# ---------------------------------------------------------------------------
SLIDES = [
    {
        "titre": "1. Choisir le PDF entrée et sa sortie",
        "texte": "Cliquez sur \"Choisir...\" et selectionnez votre PDF. Le logiciel propose une sortie par defaut, que vous pouvez modifier si vous le souhaitez.",
        "image": "diapo1.png",
    },
    {
        "titre": "2. Generer le livret",
        "texte": "Cliquez sur \"Generer le livret\". Vous verrez un détail des pages traitées. Vous pourrez êtres averti si le nombre de pages est impair ou non multiple de 4.",
        "image": "diapo2.png",
    }
]
IMAGES_DIR = Path(__file__).resolve().parent


def split_pdf(input_pdf_path: Path, output_dir: Path, log) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    reader = PdfReader(str(input_pdf_path))
    total_pages = len(reader.pages)

    if total_pages == 0:
        log(f"Aucune page trouvee dans {input_pdf_path}")
        return []

    paths = []
    for index, page in enumerate(reader.pages, start=1):
        writer = PdfWriter()
        writer.add_page(page)
        output_file = output_dir / f"page_{index:03}.pdf"
        with output_file.open("wb") as out_pdf:
            writer.write(out_pdf)
        paths.append(output_file)
        log(f"Sauvegarde : {output_file}")

    return paths


def build_pair_order(total_pages: int) -> list[tuple[int, int]]:
    # Nombre impair : on ajoute une page blanche virtuelle a la fin
    n = total_pages + total_pages % 2

    pairs = []
    for i in range(1, n // 2 + 1):
        left, right = i, n + 1 - i
        if i % 2 == 1:
            left, right = right, left
        pairs.append((left, right))

    return pairs


def merge_pair_to_a4_landscape(
    reader: PdfReader,
    left_page_num: int,
    right_page_num: int,
    writer: PdfWriter,
) -> None:
    """
    Place la page 'left_page_num' a gauche et 'right_page_num' a droite
    sur une feuille A4 paysage (2 x A5), puis ajoute la page au writer.
    Un numero de page au-dela de la fin du PDF laisse l'emplacement blanc.

    La zone visible d'une page est sa CropBox (ce qu'affiche un lecteur PDF).
    merge_transformed_page() applique la meme transformation au contenu ET a
    la zone de decoupe, ce qui evite les pages tronquees.
    """
    A4_WIDTH, A4_HEIGHT = 595.28, 841.89
    OUT_WIDTH, OUT_HEIGHT = A4_HEIGHT, A4_WIDTH
    HALF_WIDTH = OUT_WIDTH / 2

    blank = writer.add_blank_page(width=OUT_WIDTH, height=OUT_HEIGHT)

    for slot_index, page_num in enumerate((left_page_num, right_page_num)):
        if page_num > len(reader.pages):
            continue  # page blanche

        tmp_writer = PdfWriter()
        tmp_writer.add_page(reader.pages[page_num - 1])
        src_page = tmp_writer.pages[0]

        if src_page.rotation % 360:
            src_page.transfer_rotation_to_content()

        box = src_page.cropbox
        box_left = float(box.left)
        box_bottom = float(box.bottom)
        box_w = float(box.width)
        box_h = float(box.height)

        # pypdf decoupe selon la TrimBox : on l'aligne sur la zone visible
        src_page.trimbox = RectangleObject(
            [box_left, box_bottom, box_left + box_w, box_bottom + box_h]
        )

        scale = min(HALF_WIDTH / box_w, OUT_HEIGHT / box_h)
        offset_x = slot_index * HALF_WIDTH + (HALF_WIDTH - box_w * scale) / 2
        offset_y = (OUT_HEIGHT - box_h * scale) / 2

        transformation = (
            Transformation()
            .translate(-box_left, -box_bottom)
            .scale(scale, scale)
            .translate(offset_x, offset_y)
        )
        blank.merge_transformed_page(src_page, transformation)


def build_booklet(input_pdf_path: Path, output_pdf_path: Path, log) -> None:
    reader = PdfReader(str(input_pdf_path))
    total_pages = len(reader.pages)

    if total_pages == 0:
        log(f"Aucune page trouvee dans {input_pdf_path}")
        return

    if total_pages % 2 != 0:
        log("Nombre de pages impair : une page blanche est ajoutee a la fin.")

    pairs = build_pair_order(total_pages)

    writer = PdfWriter()
    for left, right in pairs:
        log(f"Assemblage : page {left} + page {right}")
        merge_pair_to_a4_landscape(reader, left, right, writer)

    output_pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with output_pdf_path.open("wb") as f:
        writer.write(f)

    log(f"PDF final ecrit : {output_pdf_path} ({len(pairs)} feuille(s) A4 paysage)")


def warn_pages_number(input_pdf: Path, log) -> int:
    reader = PdfReader(str(input_pdf))
    total_pages = len(reader.pages)

    log(f"Nombre de pages detectees : {total_pages}")

    final_pages = total_pages + total_pages % 2

    if total_pages % 2 != 0:
        log(
            f"Le nombre de pages ({total_pages}) est impair : "
            "une confirmation sera demandee pour ajouter une page blanche."
        )

    if final_pages % 4 != 0:
        log(
            f"ATTENTION : {final_pages} pages n'est pas un multiple de 4. "
            "Le livret ne sera pas adapte a une impression recto-verso pliee."
        )

    return total_pages


class BookletApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("PDF -> Livret A5 (booklet A4 paysage)")
        self.root.geometry("640x480")
        self.root.minsize(560, 400)

        self.input_pdf: Path | None = None
        self.output_pdf: Path | None = None

        self._build_widgets()

    def _build_widgets(self) -> None:
        pad = {"padx": 10, "pady": 6}

        frame_in = tk.Frame(self.root)
        frame_in.pack(fill="x", **pad)

        tk.Label(frame_in, text="PDF d'entree :").pack(side="left")
        self.input_var = tk.StringVar(value="Aucun fichier selectionne")
        tk.Label(frame_in, textvariable=self.input_var, fg="gray", anchor="w").pack(
            side="left", fill="x", expand=True, padx=8
        )
        tk.Button(frame_in, text="Choisir...", command=self.choose_input).pack(side="right")

        frame_out = tk.Frame(self.root)
        frame_out.pack(fill="x", **pad)

        tk.Label(frame_out, text="PDF de sortie :").pack(side="left")
        self.output_var = tk.StringVar(value="")
        tk.Entry(frame_out, textvariable=self.output_var).pack(
            side="left", fill="x", expand=True, padx=8
        )
        tk.Button(frame_out, text="Changer...", command=self.choose_output).pack(side="right")

        frame_action = tk.Frame(self.root)
        frame_action.pack(fill="x", **pad)

        self.run_button = tk.Button(
            frame_action, text="Generer le livret", command=self.run_conversion, state="disabled"
        )
        self.run_button.pack(side="left")

        tk.Button(frame_action, text="Comment ça marche", command=self.show_help).pack(side="right")
        self.help_window = None

        tk.Label(self.root, text="Messages :").pack(anchor="w", padx=10)
        self.log_widget = scrolledtext.ScrolledText(self.root, height=16, state="disabled", wrap="word")
        self.log_widget.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def show_help(self) -> None:
        if self.help_window is not None and self.help_window.winfo_exists():
            self.help_window.lift()
            return

        win = tk.Toplevel(self.root)
        self.help_window = win
        win.title("Comment ça marche")
        width = min(1000, win.winfo_screenwidth() - 80)
        height = min(850, win.winfo_screenheight() - 120)
        win.geometry(f"{width}x{height}")
        win.transient(self.root)

        # La barre de navigation est placee en premier pour rester visible
        nav = tk.Frame(win)
        nav.pack(side="bottom", fill="x", padx=10, pady=10)
        title = tk.Label(win, font=("TkDefaultFont", 16, "bold"))
        title.pack(pady=(12, 6))
        text = tk.Label(win, wraplength=width - 40, justify="center")
        text.pack(padx=10)
        # La zone image prend toute la place restante ; sa taille ne depend
        # pas de l'image, ce qui permet de l'adapter a la fenetre
        zone = tk.Frame(win)
        picture = tk.Label(zone)
        picture.pack(expand=True)

        previous = tk.Button(nav, text="< Precedent")
        previous.pack(side="left")
        following = tk.Button(nav, text="Suivant >")
        following.pack(side="right")
        counter = tk.Label(nav)
        counter.pack()
        zone.pack(fill="both", expand=True, padx=10, pady=(10, 0))
        zone.pack_propagate(False)

        index = 0
        original = None  # image de la diapo en taille reelle

        def draw_picture(event=None) -> None:
            if original is None:
                return
            size = (max(1, zone.winfo_width() - 4), max(1, zone.winfo_height() - 4))
            photo = ImageTk.PhotoImage(
                ImageOps.contain(original, size, Image.LANCZOS), master=win
            )
            picture.configure(image=photo, text="")
            picture.image = photo  # garde une reference, sinon l'image disparait

        def show(step: int) -> None:
            nonlocal index, original
            index = max(0, min(len(SLIDES) - 1, index + step))
            slide = SLIDES[index]
            title.configure(text=slide["titre"])
            text.configure(text=slide["texte"])

            original, message = None, ""
            if slide["image"]:
                path = IMAGES_DIR / slide["image"]
                try:
                    with Image.open(path) as img:
                        original = img.convert("RGBA")
                except OSError:
                    message = f"(image introuvable ou illisible : {path.name})"
            picture.configure(image="", text=message)
            picture.image = None
            win.update_idletasks()
            draw_picture()

            counter.configure(text=f"{index + 1} / {len(SLIDES)}")
            previous.configure(state="normal" if index > 0 else "disabled")
            following.configure(state="normal" if index < len(SLIDES) - 1 else "disabled")

        previous.configure(command=lambda: show(-1))
        following.configure(command=lambda: show(1))
        zone.bind("<Configure>", draw_picture)
        show(0)

    def log(self, message: str) -> None:
        def _append():
            self.log_widget.configure(state="normal")
            self.log_widget.insert("end", message + "\n")
            self.log_widget.see("end")
            self.log_widget.configure(state="disabled")

        self.root.after(0, _append)

    def choose_input(self) -> None:
        path_str = filedialog.askopenfilename(
            title="Selectionner le PDF source",
            filetypes=[("Fichiers PDF", "*.pdf"), ("Tous les fichiers", "*.*")],
        )
        if not path_str:
            return

        self.input_pdf = Path(path_str)
        self.input_var.set(str(self.input_pdf))

        default_output = self.input_pdf.with_name(self.input_pdf.stem + "_livret.pdf")
        self.output_pdf = default_output
        self.output_var.set(str(default_output))

        self.run_button.configure(state="normal")

        try:
            warn_pages_number(self.input_pdf, self.log)
        except Exception as exc:
            self.log(f"Erreur lors de la lecture du PDF : {exc}")

    def choose_output(self) -> None:
        if not self.input_pdf:
            messagebox.showwarning("Attention", "Selectionnez d'abord un PDF d'entree.")
            return

        path_str = filedialog.asksaveasfilename(
            title="Enregistrer le PDF genere sous...",
            defaultextension=".pdf",
            initialdir=str(self.input_pdf.parent),
            initialfile=self.input_pdf.stem + "_livret.pdf",
            filetypes=[("Fichiers PDF", "*.pdf")],
        )
        if path_str:
            self.output_var.set(path_str)

    def run_conversion(self) -> None:
        if not self.input_pdf or not self.input_pdf.exists():
            messagebox.showerror("Erreur", "Le fichier d'entree est introuvable.")
            return

        output_str = self.output_var.get().strip()
        if not output_str:
            messagebox.showerror("Erreur", "Veuillez indiquer un fichier de sortie.")
            return

        self.output_pdf = Path(output_str)

        try:
            total_pages = len(PdfReader(str(self.input_pdf)).pages)
        except Exception as exc:
            messagebox.showerror("Erreur", f"Impossible de lire le PDF : {exc}")
            return

        if total_pages % 2 != 0 and not messagebox.askokcancel(
            "Ajout d'une page blanche",
            f"Votre PDF contient {total_pages} pages (nombre impair).\n\n"
            "Chaque feuille du livret place deux pages cote a cote : "
            "une page blanche doit donc etre ajoutee a la fin.\n\n"
            "Confirmer l'ajout de la page blanche ?",
        ):
            self.log("Generation annulee : ajout de la page blanche refuse.")
            return

        self.run_button.configure(state="disabled")

        thread = threading.Thread(target=self._process, daemon=True)
        thread.start()

    def _process(self) -> None:
        try:
            warn_pages_number(self.input_pdf, self.log)

            build_booklet(self.input_pdf, self.output_pdf, self.log)

            self.root.after(0, lambda: messagebox.showinfo(
                "Termine", f"Livret genere avec succes :\n{self.output_pdf}"
            ))
        except Exception as exc:
            self.log("Erreur : " + str(exc))
            self.log(traceback.format_exc())
            self.root.after(0, lambda: messagebox.showerror("Erreur", str(exc)))
        finally:
            self.root.after(0, lambda: self.run_button.configure(state="normal"))


def main() -> None:
    root = tk.Tk()
    app = BookletApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()