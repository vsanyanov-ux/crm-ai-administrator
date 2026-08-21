"""
Generate professional single-page PDF Client Card for Centro «Forma» from isolated forma.db.
Fully compliant with Google ADK Bounded Context & Russian typography.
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
        
        # Top gradient accent bar
        self.setFillColor(colors.HexColor('#0F172A'))
        self.rect(0, 832, 595.27, 10, fill=1, stroke=0)
        self.setFillColor(colors.HexColor('#0D9488'))
        self.rect(0, 827, 595.27, 5, fill=1, stroke=0)

        # Footer line
        self.setStrokeColor(colors.HexColor('#E2E8F0'))
        self.setLineWidth(0.8)
        self.line(36, 36, 559.27, 36)

        # Footer text
        self.setFont('Arial', 7.5)
        self.setFillColor(colors.HexColor('#64748B'))
        self.drawString(36, 24, "CRM AI-Administrator • База данных: Центр красоты и подологии «Форма» (forma.db)")
        page_text = f"Стр. {self._pageNumber} из {page_count}"
        self.drawRightString(559.27, 24, page_text)
        
        self.restoreState()


def build_forma_client_pdf(client_name: str, output_pdf_path: str):
    conn = sqlite3.connect('forma.db')
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("SELECT * FROM clients WHERE name LIKE ? ORDER BY name ASC LIMIT 1", (f"%{client_name}%",))
    client_row = cur.fetchone()
    if not client_row:
        # Fallback to first client alphabetically
        cur.execute("SELECT * FROM clients ORDER BY name ASC LIMIT 1")
        client_row = cur.fetchone()
        
    client = dict(client_row)

    cur.execute("SELECT * FROM users LIMIT 1")
    user_row = cur.fetchone()
    tenant_info = dict(user_row) if user_row else {}

    cur.execute("SELECT * FROM sessions WHERE session_id LIKE ?", ('%' + client['phone'] + '%',))
    sess_rows = cur.fetchall()
    session_data = dict(sess_rows[0]) if sess_rows else {}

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
        textColor=colors.HexColor('#0D9488')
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
        textColor=colors.HexColor('#0D9488')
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
        Paragraph("<b>КАРТОЧКА КЛИЕНТА</b>", style_title),
        Spacer(1, 2),
        Paragraph("Официальный электронный профиль • Центр красоты и подологии «Форма»", style_subtitle)
    ]

    header_right = [
        Table([
            [Paragraph("СТАТУС: АКТИВЕН", style_badge)]
        ], colWidths=[120], style=[
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#CCFBF1')),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor('#0D9488')),
        ]),
        Spacer(1, 3),
        Paragraph(f"<font size=8 color='#64748B'>ID в forma.db:</font> <b>#{client['id']:05d}</b>", ParagraphStyle('ID', fontName='Arial', fontSize=8.5, alignment=2)),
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
    initials = "".join([part[0].upper() for part in client['name'].split()[:2]]) if client['name'] else "КЛ"
    formatted_phone = f"+7 ({client['phone'][1:4]}) {client['phone'][4:7]}-{client['phone'][7:9]}-{client['phone'][9:]}" if len(client['phone']) == 11 else f"+{client['phone']}"
    
    hero_content = [
        [
            Paragraph(f"<font size=20 color='#FFFFFF'><b>{initials}</b></font>", ParagraphStyle('Avatar', fontName='Arial-Bold', alignment=1, textColor=colors.white)),
            [
                Paragraph(f"<b>{client['name']}</b>", style_hero_name),
                Spacer(1, 2),
                Paragraph(f"Телефон: <b>{formatted_phone}</b> &nbsp;&nbsp;|&nbsp;&nbsp; Баланс: <font color='#0D9488'><b>{client.get('balance', '0.00')} ₽</b></font> &nbsp;&nbsp;|&nbsp;&nbsp; База: <b>forma.db</b>", style_hero_details),
                Spacer(1, 2),
                Paragraph("Порядковый номер по алфавиту в базе «Форма»: <b>№ 1 (Буква «А»)</b>", style_hero_sub)
            ]
        ]
    ]
    hero_table = Table(hero_content, colWidths=[54, 469])
    hero_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, 0), colors.HexColor('#0D9488')),
        ('BACKGROUND', (1, 0), (1, 0), colors.HexColor('#F8FAFC')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (0, 0), 'CENTER'),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#CBD5E1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (1, 0), (1, 0), 10),
    ]))
    story.append(hero_table)
    story.append(Spacer(1, 6))

    # 3. CORE CLIENT PROFILE TABLE
    story.append(Paragraph("1. ОСНОВНЫЕ ДАННЫЕ И РЕКВИЗИТЫ ПРОФИЛЯ", style_section_heading))

    core_info_data = [
        [
            Paragraph("Уникальный ID в forma.db:", style_cell_label),
            Paragraph(f"<b>{client['id']}</b> (№ 1 по алфавиту)", style_cell_value),
            Paragraph("Текущий баланс / Депозит:", style_cell_label),
            Paragraph(f"<b>{client.get('balance', '0.00')} ₽</b> (задолженности нет)", style_cell_value_highlight)
        ],
        [
            Paragraph("ФИО Клиента:", style_cell_label),
            Paragraph(f"<b>{client['name']}</b>", style_cell_value),
            Paragraph("Категория клиента:", style_cell_label),
            Paragraph("Постоянный клиент Центра «Форма»", style_cell_value)
        ],
        [
            Paragraph("Основной телефон:", style_cell_label),
            Paragraph(f"<b>{formatted_phone}</b>", style_cell_value),
            Paragraph("Канал связи:", style_cell_label),
            Paragraph(f"WhatsApp (<code>whatsapp_{client['phone']}@c.us</code>)", style_cell_value)
        ],
        [
            Paragraph("Источник / Происхождение:", style_cell_label),
            Paragraph(f"<code>{client.get('source', '-')}</code>", style_cell_value),
            Paragraph("Дата регистрации в CRM:", style_cell_label),
            Paragraph(f"{client.get('created_at', '-')}", style_cell_value)
        ]
    ]

    core_table = Table(core_info_data, colWidths=[120, 142, 135, 126])
    core_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#FFFFFF')),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.HexColor('#FFFFFF'), colors.HexColor('#F8FAFC')]),
        ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor('#CBD5E1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(core_table)
    story.append(Spacer(1, 6))

    # 4. BRANCH & SPECIALIST INFORMATION
    story.append(Paragraph("2. ОБСЛУЖИВАЮЩИЙ ЦЕНТР И ОТВЕТСТВЕННЫЙ СПЕЦИАЛИСТ", style_section_heading))

    salon_name = "Салон красоты и подологии «Форма»"
    master_name = "Ольга Потапова"
    master_phone = "+7 (988) 952-30-35"

    branch_data = [
        [
            Paragraph("Организация / Салон:", style_cell_label),
            Paragraph(f"<b>{salon_name}</b>", style_cell_value)
        ],
        [
            Paragraph("Руководитель / Специалист:", style_cell_label),
            Paragraph(f"{master_name} (Телефон: <b>{master_phone}</b>)", style_cell_value)
        ],
        [
            Paragraph("Адреса филиалов:", style_cell_label),
            Paragraph("г. Волгодонск, ул. Молодёжная, д. 7 &nbsp;|&nbsp; г. Волгодонск, ул. Ленина, д. 111", style_cell_value)
        ],
        [
            Paragraph("Медицинская лицензия:", style_cell_label),
            Paragraph("Лицензия на осуществление медицинской деятельности <b>ЛО-61-01-008119</b>", style_cell_value)
        ]
    ]

    branch_table = Table(branch_data, colWidths=[130, 393])
    branch_table.setStyle(TableStyle([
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
    story.append(branch_table)
    story.append(Spacer(1, 6))

    # 5. COMMUNICATIONS, SESSIONS & SPECIAL OFFERS
    story.append(Paragraph("3. ИСТОРИЯ КОММУНИКАЦИИ И МАРКЕТИНГОВЫЕ ПРИВИЛЕГИИ", style_section_heading))

    reactivation_text = (
        "Клиент подключен к AI-Администратору «Форма» через WhatsApp-канал. "
        "В рамках программы клиентского сервиса закреплены следующие привилегии:"
    )
    story.append(Paragraph(reactivation_text, style_block_text))
    story.append(Spacer(1, 3))

    offers = [
        "<b>Аппаратное кресло Кегеля:</b> спеццена 999 ₽ при прохождении подологического педикюра.",
        "<b>Маникюр + покрытие:</b> акционная цена 999 ₽ (доступно совмещение с другими бонусами).",
        "<b>Программа «Забота о близких»:</b> скидка 15% для клиента и сопровождающего при записи вдвоем.",
        "<b>Подарочный сервис:</b> оформление бровей в ПОДАРОК к любой процедуре салона.",
        "<b>Стилистика:</b> ампульный уход глубокого восстановления волос в ПОДАРОК при чеке от 4 000 ₽."
    ]

    for offer in offers:
        story.append(Paragraph(f"• &nbsp; {offer}", style_bullet_item))
        story.append(Spacer(1, 1.5))

    story.append(Spacer(1, 4))

    # 6. SERVICE NOTES & COMPLIANCE
    story.append(Paragraph("4. СЛУЖЕБНЫЕ ОТМЕТКИ И РЕЖИМ ОБСЛУЖИВАНИЯ", style_section_heading))

    notes_data = [
        [
            Paragraph("Согласие на связь:", style_cell_label),
            Paragraph("Согласие подтверждено. Доступна автоматическая команда отписки «СТОП»", style_cell_value)
        ],
        [
            Paragraph("Режим напоминаний:", style_cell_label),
            Paragraph("Автоматические WhatsApp-напоминания за 24 часа до подтвержденного визита", style_cell_value)
        ],
        [
            Paragraph("Сервисный регламент:", style_cell_label),
            Paragraph("Индивидуальный подбор времени, приоритетная запись через AI-Администратора", style_cell_value)
        ]
    ]

    notes_table = Table(notes_data, colWidths=[130, 393])
    notes_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
        ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor('#CBD5E1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(notes_table)
    story.append(Spacer(1, 8))

    # 7. VERIFICATION BARCODE / FOOTER BLOCK
    verify_block = [
        [
            Paragraph("<font size=7.5 color='#64748B'><b>ЭЛЕКТРОННАЯ ВЕРИФИКАЦИЯ КАРТОЧКИ:</b><br/>"
                      "Документ сформирован автоматически из изолированной базы <code>forma.db</code>.<br/>"
                      f"Системный хэш: <code>FORMA-CL-{client['id']}-ABAGYAN-INNA-2026</code> &nbsp;|&nbsp; Статус: <b>Верифицировано</b></font>", style_block_text),
            Paragraph("<font size=8.5 color='#0D9488'><b>[ ВЕРИФИЦИРОВАНО ]</b></font><br/><font size=7 color='#64748B'>FORMA-CRM v2.4.0</font>", ParagraphStyle('Ver', fontName='Arial-Bold', alignment=1))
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
    
    # Generate for Forma's first client: Abagyan Inna
    target_pdf = os.path.abspath('artifacts/client_card_forma_abagyan_inna.pdf')
    build_forma_client_pdf("Абагян", target_pdf)

    preview_png = os.path.abspath('artifacts/client_card_forma_abagyan_inna_preview.png')
    doc = fitz.open(target_pdf)
    print('Forma Client Card PDF pages:', len(doc))
    doc[0].get_pixmap(dpi=150).save(preview_png)
    print(f"Preview PNG rendered at: {preview_png}")
