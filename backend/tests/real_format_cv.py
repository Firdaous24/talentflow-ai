"""A fictional CV that reproduces common real-world formats, generated at test time.

Never a real CV: invented name and numbers, example.com addresses, no date of birth unless a
test asks for an invented one to prove it is never extracted. It reproduces:

- a header with icon glyphs (ZapfDingbats) in front of the phone, e-mail and profile links;
  LinkedIn and GitHub shown as a bare handle, with the URL only in a PDF link annotation;
- French headings: Profil, Expériences professionnelles, Compétences techniques, Formation,
  Projets sélectionnés, Langues;
- experience rows « Title    Fév. 2026 – Août 2026 », the employer on the next line, then bullets;
- technical skills in two columns under subtitles, with an isolated phrase;
- projects written « Project name : description »;
- every language on one line, separated by « | ».
"""

import pymupdf

NAME = "Inès Exemple"
PHONE = "+212 6 12 34 56 78"
EMAIL = "ines.exemple@example.com"
HANDLE = "ines-exemple"
LINKEDIN = "https://www.linkedin.com/in/ines-exemple"
GITHUB = "https://github.com/ines-exemple"
LANGUAGES = "Arabe : langue maternelle | Français : maîtrise professionnelle | Anglais : niveau professionnel"
LEFT, RIGHT_COLUMN, RIGHT_EDGE = 40, 310, 555
ICONS = {"phone": "☎", "email": "✉", "linkedin": "➜", "github": "➤", "place": "✈"}


def real_format_cv(birth_date: str | None = None, body_link: str | None = None, header_links: bool = True) -> bytes:
    """The PDF bytes. ``birth_date`` adds an invented « Née le … » header line; ``body_link`` adds a
    link annotation on a project line (outside the contact area); ``header_links`` False keeps the
    handles without their link annotations."""
    with pymupdf.open() as document:
        page = document.new_page(width=595, height=842)
        # A text writer keeps every character (en dashes, bullets, accents, icons) in the text layer.
        writer = pymupdf.TextWriter(page.rect)
        fonts = {False: pymupdf.Font("helv"), True: pymupdf.Font("hebo")}
        dingbats = pymupdf.Font("zadb")

        def text(x, y, value, bold=False, size=10):
            writer.append((x, y), value, font=fonts[bold], fontsize=size)
            return pymupdf.Rect(x, y - size, x + fonts[bold].text_length(value, fontsize=size), y + 2)

        def right(y, value):
            text(RIGHT_EDGE - fonts[False].text_length(value, fontsize=10), y, value)

        def contact(x, y, icon, value, uri=None):
            writer.append((x, y), ICONS[icon], font=dingbats, fontsize=9)
            area = text(x + 13, y, value)
            if uri and header_links:
                page.insert_link({"kind": pymupdf.LINK_URI, "from": area, "uri": uri})

        # Header: name, title, contact rows with icons. The handles carry the URLs as links.
        text(LEFT, 52, NAME, bold=True, size=20)
        text(LEFT, 70, "Data Scientist · IA générative", size=11)
        contact(LEFT, 88, "phone", PHONE)
        contact(190, 88, "email", EMAIL)
        contact(400, 88, "linkedin", HANDLE, LINKEDIN)
        contact(LEFT, 102, "place", "Casablanca, Maroc")
        contact(400, 102, "github", HANDLE, GITHUB)
        if birth_date:
            text(LEFT, 116, f"Née le {birth_date}")

        text(LEFT, 140, "Profil", bold=True, size=12)
        text(LEFT, 155, "Data scientist junior, orientée IA générative et aide à la décision.")

        text(LEFT, 182, "Expériences professionnelles", bold=True, size=12)
        rows = [
            ("Data Scientist Stagiaire", "Fév. 2026 – Août 2026", "Exemple Analytics", [
                "• Conception d'un assistant RAG avec LangChain, LlamaIndex et Neo4j.",
                "• Suivi des expériences avec MLflow et graphiques Matplotlib.",
            ]),
            ("Analyste Data Stagiaire", "Juil. 2025 – Août 2025", "Démo Conseil", [
                "• Tableaux de bord Power BI (DAX, Power Query), flux Talend.",
            ]),
        ]
        y = 198
        for title, dates, employer, bullets in rows:
            text(LEFT, y, title, bold=True)
            right(y, dates)
            text(LEFT, y + 13, employer)
            for index, bullet in enumerate(bullets):
                text(LEFT + 8, y + 26 + 13 * index, bullet)
            y += 26 + 13 * len(bullets) + 10

        text(LEFT, 300, "Compétences techniques", bold=True, size=12)
        columns = {
            LEFT: [("Intelligence Artificielle", True), ("Python, PyTorch, LangChain, LlamaIndex", False), ("Hugging Face Transformers", False),
                   ("Data & Business Intelligence", True), ("Power BI, DAX, Power Query, Talend", False), ("PySpark, Matplotlib", False), ("analyse et visualisation de données", False)],
            RIGHT_COLUMN: [("Développement & APIs", True), ("Spring Boot, Vue.js, Symfony", False), ("HTML, CSS, REST APIs", False),
                           ("Bases de données & Outils", True), ("PostgreSQL, Neo4j, MongoDB", False), ("Git, GitHub, MLflow", False), ("Odoo, Salesforce", False)],
        }
        for x, lines in columns.items():
            for index, (value, bold) in enumerate(lines):
                text(x, 316 + 13 * index, value, bold=bold)

        text(LEFT, 420, "Formation", bold=True, size=12)
        text(LEFT, 436, "Diplôme d'ingénieur en informatique", bold=True)
        right(436, "Sept. 2021 – Juil. 2026")
        text(LEFT, 449, "École Exemple d'Ingénieurs")

        text(LEFT, 476, "Projets sélectionnés", bold=True, size=12)
        project = text(LEFT, 492, "Assistant documentaire : recherche sémantique avec LlamaIndex et Neo4j.")
        text(LEFT, 505, "Tableau de bord RH : suivi des effectifs avec Power BI et DAX.")
        if body_link:
            page.insert_link({"kind": pymupdf.LINK_URI, "from": project, "uri": body_link})

        text(LEFT, 532, "Langues", bold=True, size=12)
        text(LEFT, 548, LANGUAGES)

        writer.write_text(page)
        return document.tobytes()
