# -*- coding: utf-8 -*-
"""Floating hover tooltip card (`ChartHoverCard`) for dashboard charts."""

from typing import Dict, Any
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QFrame, QLabel, QGraphicsDropShadowEffect
from PySide6.QtCore import Qt, QPoint, QRect
from PySide6.QtGui import QColor
from i18n import is_rtl, tr
from ui.formatting import format_money, format_money_ltr

class ChartHoverCard(QFrame):
    """
    Carte flottante d'infobulle persistante et élégante :
    - Reste affichée sans jamais disparaître prématurément durant le survol d'une colonne.
    - Fond 100% blanc avec bordure subtile et ombre portée moderne.
    - Totalement indépendante des thèmes système ou du mode sombre OS.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        # Permet aux événements de souris de traverser la carte vers le graphique
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setObjectName("HoverDetailCard")
        self.setStyleSheet("""
            QFrame#HoverDetailCard {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 10px;
            }
        """)

        # Ombre portée douce
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(18)
        shadow.setColor(QColor(15, 23, 42, 45))
        shadow.setOffset(0, 5)
        self.setGraphicsEffect(shadow)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)

        # En-tête : Période
        self.lbl_period = QLabel("", self)
        self.lbl_period.setStyleSheet("""
            font-size: 12px;
            font-weight: 800;
            color: #0f172a;
            border-bottom: 1px solid #e2e8f0;
            padding-bottom: 4px;
            margin-bottom: 2px;
        """)
        layout.addWidget(self.lbl_period)

        # Ligne Entrées (Achats)
        self.row_in = QHBoxLayout()
        self.lbl_in_title = QLabel("", self)
        self.lbl_in_title.setStyleSheet("font-size: 11px; font-weight: 600; color: #64748b;")
        self.lbl_in_val = QLabel("0,00 DA", self)
        self.lbl_in_val.setStyleSheet("font-size: 11px; font-weight: 800; color: #047857;")
        self.row_in.addWidget(self.lbl_in_title)
        self.row_in.addStretch()
        self.row_in.addWidget(self.lbl_in_val)
        layout.addLayout(self.row_in)

        # Ligne Sorties (Consommation)
        self.row_out = QHBoxLayout()
        self.lbl_out_title = QLabel("", self)
        self.lbl_out_title.setStyleSheet("font-size: 11px; font-weight: 600; color: #64748b;")
        self.lbl_out_val = QLabel("0,00 DA", self)
        self.lbl_out_val.setStyleSheet("font-size: 11px; font-weight: 800; color: #DC2626;")
        self.row_out.addWidget(self.lbl_out_title)
        self.row_out.addStretch()
        self.row_out.addWidget(self.lbl_out_val)
        layout.addLayout(self.row_out)

        # Ligne Solde Net
        self.row_net = QHBoxLayout()
        self.lbl_net_title = QLabel("", self)
        self.lbl_net_title.setStyleSheet("font-size: 11px; font-weight: 700; color: #334155;")
        self.lbl_net_val = QLabel("0,00 DA", self)
        self.lbl_net_val.setStyleSheet("font-size: 11px; font-weight: 800; color: #007572;")
        self.row_net.addWidget(self.lbl_net_title)
        self.row_net.addStretch()
        self.row_net.addWidget(self.lbl_net_val)
        layout.addLayout(self.row_net)

        # Ligne Transactions
        self.lbl_tx = QLabel("", self)
        self.lbl_tx.setStyleSheet("""
            font-size: 10px;
            font-weight: 500;
            color: #64748b;
            border-top: 1px dashed #e2e8f0;
            padding-top: 4px;
            margin-top: 2px;
        """)
        layout.addWidget(self.lbl_tx)

        self.retranslate_ui()
        self.hide()

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_in_title.setText(tr("dashboard.charts.in_label"))
        self.lbl_out_title.setText(tr("dashboard.charts.out_label"))
        self.lbl_net_title.setText(tr("dashboard.charts.net_label"))

    def update_and_show(self, data: Dict[str, Any], mouse_pos: QPoint, bounds: QRect):
        """Met à jour les informations et positionne la carte sans collision"""
        val_in = data.get('in', 0.0)
        val_out = data.get('out', 0.0)
        net_val = val_in - val_out
        cnt_in = data.get('count_in', 0)
        cnt_out = data.get('count_out', 0)

        # 1. Période
        self.lbl_period.setText(f"{data.get('detail', '')}")

        # 2. Valeurs formatées
        self.lbl_in_val.setText(format_money(val_in, 'DA'))
        self.lbl_out_val.setText(format_money(val_out, 'DA'))

        net_prefix = "+" if net_val > 0 else ""
        self.lbl_net_val.setText(format_money_ltr(net_val, 'DA', prefix=net_prefix))
        if net_val > 0:
            self.lbl_net_val.setStyleSheet("font-size: 11px; font-weight: 800; color: #1e824c;")
        elif net_val < 0:
            self.lbl_net_val.setStyleSheet("font-size: 11px; font-weight: 800; color: #c0392b;")
        else:
            self.lbl_net_val.setStyleSheet("font-size: 11px; font-weight: 800; color: #334155;")

        # 3. Détail des transactions
        if cnt_in > 0 or cnt_out > 0:
            self.lbl_tx.setText(tr("dashboard.charts.tx_summary", count_in=cnt_in, count_out=cnt_out))
            self.lbl_tx.setVisible(True)
        else:
            self.lbl_tx.setVisible(False)

        self.adjustSize()
        card_w = max(self.sizeHint().width(), 230)
        card_h = max(self.sizeHint().height(), 120)
        self.resize(card_w, card_h)

        # Positionnement intelligent par rapport au curseur
        offset_x = 18
        offset_y = 18

        target_x = mouse_pos.x() + offset_x
        target_y = mouse_pos.y() - card_h - 10

        # Éviter le débordement à droite
        if target_x + card_w > bounds.right() - 15:
            target_x = mouse_pos.x() - card_w - offset_x

        # Éviter le débordement en haut
        if target_y < bounds.top() + 10:
            target_y = mouse_pos.y() + offset_y

        # Éviter le débordement en bas
        if target_y + card_h > bounds.bottom() - 10:
            target_y = bounds.bottom() - card_h - 10

        self.move(max(10, target_x), max(10, target_y))
        self.show()
        self.raise_()
