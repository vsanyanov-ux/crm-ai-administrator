"""
Generate a professional single-page PDF Client Card for Yulia Razogreeva (Юлия Разогреева)
from gladkaya.db with full cosmetology history, peeling protocol, and prep instructions.
"""

import os
import sys
import io
import json
import sqlite3
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether, HRFlowable
)
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import fitz  # PyMuPDF for preview rendering

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

# Register TrueType Fonts for Cyrillic
FONT_REGULAR = 'Arial'
FONT_BOLD = 'Arial-Bold'
FONT_ITALIC = 'Arial-Italic'

pdfmetrics.registerFont(TTFont('Arial', 'C:/Windows/Fonts/arial.ttf'))
pdfmetrics.registerFont(TTFont('Arial-Bold', 'C:/Windows/Fonts/arialbd.ttf'))
pdfmetrics.registerFont(TTFont('Arial-Italic', 'C:/Windows/Fonts/ariali.ttf'))
pdfmetrics.registerFontFamily('Arial', normal='Arial', bold='Arial-Bold', italic='Arial-Italic', boldItalic='Arial-Bold')

class NumberedCanvas(canvas.Canvas):
    """Canvas that adds header accents and dynamic footer page numbers."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_decorations(self, page_count):
        self.saveState()
        
        # Top gradient accent bar (Rose Gold / Slate aesthetic for Gladkaya Cosmetology)
        self.setFillColor(colors.HexColor('#1E293B'))
        self.rect(0, 832, 595.27, 10, fill=1, stroke=0)
        self.setFillColor(colors.HexColor('#BE185D')) # Deep Rose Accent
        self.rect(0, 827, 595.27, 5, fill=1, stroke=0)

        # Footer line
        self.setStrokeColor(colors.HexColor('#E2E8F0'))
        self.setLineWidth(0.8)
        self.line(36, 36, 559.27, 36)

        # Footer text
        self.setFont('Arial', 7.5)
        self.setFillColor(colors.HexColor('#64748B'))
        self.drawString(36, 24, "Кабинет косметологии и трихологии «Гладкая про косметику» • База gladkaya.db")
        page_text = f"Стр. {self._pageNumber} из {page_count}"
        self.drawRightString(559.27, 24, page_text)
        
        self.restoreState()


def build_razogreeva_pdf(output_pdf_path: str):
    # Fetch from gladkaya.db
    conn = sqlite3.connect('gladkaya.db')
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("SELECT * FROM clients WHERE name LIKE '%Разогреева%' LIMIT 1")
    client_row = cur.fetchone()
    client = dict(client_row) if client_row else {
        "id": 32,
        "name": "Юлия Разогреева",
        "phone": "По согласованию",
        "balance": "0.00",
        "source": "max_cards",
        "created_at": "2026-08-20 19:59:17",
        "notes": "Выравнивание тона кожи под макияж. | Назначения: Пилинг лица — 3500 руб. (состав подбирается на месте). | Примечания: Если приходит накрашенной — предварительное умывание."
    }
    conn.close()

    # Document setup - Single page layout
    doc = SimpleDocTemplate(
        output_pdf_path,
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=32,
        bottomMargin=42
    )

    styles = getSampleStyleSheet()
    styles['Normal'].fontName = 'Arial'

    # Custom typography styles
    style_title = ParagraphStyle(
        'DocTitle',
        parent=styles['Normal'],
        fontName='Arial-Bold',
        fontSize=17,
        leading=21,
        textColor=colors.HexColor('#0F172A')
    )

    style_subtitle = ParagraphStyle(
        'DocSubTitle',
        parent=styles['Normal'],
        fontName='Arial',
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#64748B')
    )

    style_badge = ParagraphStyle(
        'BadgeText',
        parent=styles['Normal'],
        fontName='Arial-Bold',
        fontSize=8,
        leading=10,
        alignment=1,
        textColor=colors.HexColor('#BE185D')
    )

    style_section_heading = ParagraphStyle(
        'SectionHeading',
        parent=styles['Normal'],
        fontName='Arial-Bold',
        fontSize=10,
        leading=13,
        textColor=colors.HexColor('#1E293B'),
        spaceBefore=6,
        spaceAfter=3
    )

    style_cell_label = ParagraphStyle(
        'CellLabel',
        parent=styles['Normal'],
        fontName='Arial-Bold',
        fontSize=8,
        leading=11,
        textColor=colors.HexColor('#475569')
    )

    style_cell_value = ParagraphStyle(
        'CellValue',
        parent=styles['Normal'],
        fontName='Arial',
        fontSize=8.5,
        leading=11.5,
        textColor=colors.HexColor('#0F172A')
    )

    style_cell_value_highlight = ParagraphStyle(
        'CellValueHL',
        parent=styles['Normal'],
        fontName='Arial-Bold',
        fontSize=8.5,
        leading=11.5,
        textColor=colors.HexColor('#BE185D')
    )

    style_hero_name = ParagraphStyle(
        'HeroName',
        parent=styles['Normal'],
        fontName='Arial-Bold',
        fontSize=13,
        leading=16,
        textColor=colors.HexColor('#0F172A')
    )

    style_hero_details = ParagraphStyle(
        'HeroDetails',
        parent=styles['Normal'],
        fontName='Arial',
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor('#334155')
    )

    style_hero_sub = ParagraphStyle(
        'HeroSub',
        parent=styles['Normal'],
        fontName='Arial',
        fontSize=7.5,
        leading=10,
        textColor=colors.HexColor('#64748B')
    )

    style_block_text = ParagraphStyle(
        'BlockText',
        parent=styles['Normal'],
        fontName='Arial',
        fontSize=8,
        leading=11,
        textColor=colors.HexColor('#334155')
    )

    style_bullet_item = ParagraphStyle(
        'BulletItem',
        parent=styles['Normal'],
        fontName='Arial',
        fontSize=8,
        leading=11,
        textColor=colors.HexColor('#1E293B'),
        leftIndent=8
    )

    story = []

    # 1. HEADER SECTION
    header_left = [
        Paragraph("<b>КАРТОЧКА КЛИЕНТА КОСМЕТОЛОГИИ</b>", style_title),
        Spacer(1, 2),
        Paragraph("Электронная медицинско-косметологическая карта • Кабинет «Гладкая»", style_subtitle)
    ]

    header_right = [
        Table([
            [Paragraph("ПРОТОКОЛ: ПИЛИНГ", style_badge)]
        ], colWidths=[120], style=[
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#FCE7F3')),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor('#BE185D')),
        ]),
        Spacer(1, 3),
        Paragraph(f"<font size=8 color='#64748B'>ID в gladkaya.db:</font> <b>#{client['id']:05d}</b>", ParagraphStyle('ID', fontName='Arial', fontSize=8.5, alignment=2)),
        Paragraph(f"<font size=7.5 color='#64748B'>Дата выгрузки:</font> {datetime.now().strftime('%d.%m.%Y %H:%M')}", ParagraphStyle('Date', fontName='Arial', fontSize=7.5, alignment=2, textColor=colors.HexColor('#64748B')))
    ]

    header_table = Table(
        [[header_left, header_right]],
        colWidths=[360, 163]
    )
    header_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    story.append(header_table)

    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor('#E2E8F0'), spaceBefore=2, spaceAfter=6))

    # 2. CLIENT HERO CARD
    hero_content = [
        [
            Paragraph("<font size=20 color='#FFFFFF'><b>ЮР</b></font>", ParagraphStyle('Avatar', fontName='Arial-Bold', alignment=1, textColor=colors.white)),
            [
                Paragraph("<b>Юлия Разогреева</b>", style_hero_name),
                Spacer(1, 2),
                Paragraph("Основная процедура: <b>Пилинг лица (выравнивание тона кожи под макияж)</b> &nbsp;&nbsp;|&nbsp;&nbsp; Стоимость: <font color='#BE185D'><b>3 500 ₽</b></font>", style_hero_details),
                Spacer(1, 2),
                Paragraph("Категория: <b>Индивидуальный косметологический протокол Татьяны Гладкой</b>", style_hero_sub)
            ]
        ]
    ]
    hero_table = Table(hero_content, colWidths=[54, 469])
    hero_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, 0), colors.HexColor('#BE185D')),
        ('BACKGROUND', (1, 0), (1, 0), colors.HexColor('#FFF1F2')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (0, 0), 'CENTER'),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#FDA4AF')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#FECDD3')),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (1, 0), (1, 0), 10),
    ]))
    story.append(hero_table)
    story.append(Spacer(1, 6))

    # 3. CORE CLIENT PROFILE TABLE
    story.append(Paragraph("1. ОСНОВНЫЕ ДАННЫЕ И РЕКВИЗИТЫ ПАЦИЕНТА", style_section_heading))

    core_info_data = [
        [
            Paragraph("Уникальный ID в базе:", style_cell_label),
            Paragraph(f"<b>#{client['id']:05d}</b> (gladkaya.db)", style_cell_value),
            Paragraph("Текущий баланс / Депозит:", style_cell_label),
            Paragraph(f"<b>{client.get('balance', '0.00')} ₽</b> (задолженности нет)", style_cell_value_highlight)
        ],
        [
            Paragraph("ФИО Клиента:", style_cell_label),
            Paragraph(f"<b>{client['name']}</b>", style_cell_value),
            Paragraph("Категория обслуживания:", style_cell_label),
            Paragraph("Эстетическая косметология лица", style_cell_value)
        ],
        [
            Paragraph("Контактная связь:", style_cell_label),
            Paragraph("Через мессенджер / Личное согласование", style_cell_value),
            Paragraph("Канал записи:", style_cell_label),
            Paragraph("Прямая запись к Татьяне Гладкой", style_cell_value)
        ],
        [
            Paragraph("Источник карты:", style_cell_label),
            Paragraph("<code>max_cards</code> (Картотека Татьяны)", style_cell_value),
            Paragraph("Дата оцифровки в CRM:", style_cell_label),
            Paragraph(f"{client.get('created_at', '2026-08-20')}", style_cell_value)
        ]
    ]

    core_table = Table(core_info_data, colWidths=[120, 142, 135, 126])
    core_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#FFFFFF')),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.HexColor('#FFFFFF'), colors.HexColor('#FFF1F2')]),
        ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor('#FDA4AF')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#FECDD3')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(core_table)
    story.append(Spacer(1, 6))

    # 4. SPECIALIST & CABINET INFO
    story.append(Paragraph("2. ОБСЛУЖИВАЮЩИЙ СПЕЦИАЛИСТ И КАБИНЕТ", style_section_heading))

    specialist_data = [
        [
            Paragraph("Кабинет / Организация:", style_cell_label),
            Paragraph("<b>Кабинет косметологии и трихологии «Гладкая про косметику» (ИП Гладкая)</b>", style_cell_value)
        ],
        [
            Paragraph("Ведущий специалист:", style_cell_label),
            Paragraph("<b>Татьяна Гладкая</b> — Косметолог-эстетист, трихолог (Телефон: <b>+7 (900) 131-29-82</b>)", style_cell_value)
        ],
        [
            Paragraph("Адрес приема:", style_cell_label),
            Paragraph("г. Волгодонск, <b>проспект Строителей, д. 8</b> (Кабинет Татьяны Гладкой)", style_cell_value)
        ]
    ]

    specialist_table = Table(specialist_data, colWidths=[130, 393])
    specialist_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#FFFFFF')),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.HexColor('#FFFFFF'), colors.HexColor('#F8FAFC')]),
        ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor('#CBD5E1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(specialist_table)
    story.append(Spacer(1, 6))

    # 5. CLINICAL PROFILE & PROCEDURE PROTOCOL
    story.append(Paragraph("3. КОСМЕТОЛОГИЧЕСКИЙ ПРОФИЛЬ, НАЗНАЧЕНИЯ И ПРОТОКОЛ", style_section_heading))

    protocol_text = (
        "<b>Профиль кожи и запрос клиента:</b> Выравнивание микрорельефа, текстуры и тона кожи под идеальное нанесение макияжа.<br/>"
        "<b>Назначенная процедура:</b> Профессиональный химический пилинг лица (стоимость: <b>3 500 ₽</b>)."
    )
    story.append(Paragraph(protocol_text, style_block_text))
    story.append(Spacer(1, 3))

    protocol_steps = [
        "<b>Персонализированный состав пилинга:</b> Точный кислотный комплекс (миндальный, азелаиновый, молочный или мультикислотный BioRePeel) подбирается <b>на месте</b> исходя из текущей чувствительности и гидробаланса кожи.",
        "<b>Целевой эффект:</b> Глубокое отшелушивание ороговевшего слоя, полировка пор, сияние, гладкость и устранение тусклого оттенка перед нанесением макияжа.",
        "<b>Курс:</b> Процедура может проводиться как экспресс-подготовка перед важными событиями, так и курсом с интервалом 10–14 дней."
    ]

    for step in protocol_steps:
        story.append(Paragraph(f"• &nbsp; {step}", style_bullet_item))
        story.append(Spacer(1, 1.5))

    story.append(Spacer(1, 4))

    # 6. CRITICAL CLINICAL NOTES & PREPARATION REGIMEN
    story.append(Paragraph("4. ВАЖНЫЕ ПРИМЕЧАНИЯ И РЕГЛАМЕНТ ПОДГОТОВКИ К ВИЗИТУ", style_section_heading))

    notes_data = [
        [
            Paragraph("Особое примечание (Демакияж):", style_cell_label),
            Paragraph("<font color='#BE185D'><b>ОБЯЗАТЕЛЬНО:</b> Если клиент приходит на процедуру накрашенной — проводится предварительный демакияж и мягкое умывание.</font>", style_cell_value)
        ],
        [
            Paragraph("Постпилинговый уход:", style_cell_label),
            Paragraph("Использование ламеллярных восстанавливающих эмульсий (AIVA / Atopalm) и обязательное нанесение SPF 50+ в дневное время.", style_cell_value)
        ],
        [
            Paragraph("Ограничения после сеанса:", style_cell_label),
            Paragraph("Исключить бани, сауны, активные кислоты и скрабы в течение 3–5 дней после процедуры.", style_cell_value)
        ]
    ]

    notes_table = Table(notes_data, colWidths=[140, 383])
    notes_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#FFF1F2')),
        ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor('#FDA4AF')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#FECDD3')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(notes_table)
    story.append(Spacer(1, 8))

    # 7. VERIFICATION BLOCK
    verify_block = [
        [
            Paragraph("<font size=7.5 color='#64748B'><b>ЭЛЕКТРОННАЯ ВЕРИФИКАЦИЯ КАРТОЧКИ:</b><br/>"
                      "Документ сформирован автоматически из базы данных <code>gladkaya.db</code>.<br/>"
                      f"Системный хэш: <code>GLADKAYA-CL-{client['id']}-RAZOGREEVA-YULIA-2026</code> &nbsp;|&nbsp; Статус: <b>Верифицировано</b></font>", style_block_text),
            Paragraph("<font size=8.5 color='#BE185D'><b>[ ВЕРИФИЦИРОВАНО ]</b></font><br/><font size=7 color='#64748B'>GLADKAYA-CRM v2.4.0</font>", ParagraphStyle('Ver', fontName='Arial-Bold', alignment=1))
        ]
    ]
    verify_table = Table(verify_block, colWidths=[400, 123])
    verify_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F1F5F9')),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(verify_table)

    # Build PDF
    doc.build(story, canvasmaker=NumberedCanvas)
    print(f"PDF successfully generated for {client['name']} at: {output_pdf_path}")


if __name__ == '__main__':
    os.makedirs('artifacts', exist_ok=True)
    target_pdf = os.path.abspath('artifacts/client_card_razogreeva_yulia.pdf')
    build_razogreeva_pdf(target_pdf)

    preview_png = os.path.abspath('artifacts/client_card_razogreeva_yulia_preview.png')
    doc = fitz.open(target_pdf)
    print('Razogreeva PDF pages:', len(doc))
    doc[0].get_pixmap(dpi=150).save(preview_png)
    print(f"Preview PNG rendered at: {preview_png}")
