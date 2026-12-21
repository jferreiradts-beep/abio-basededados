from datetime import date
import flet as ft
from escudo_supabase import aviso
from pag_matricula import STATUS_CORES, janelaPagamento


MESES_STR = {
    1: "jan", 2: "fev", 3: "mar", 4: "abr", 5: "mai", 6: "jun",
    7: "jul", 8: "ago", 9: "set", 10: "out", 11: "nov", 12: "dez",
}


def gerar_meses_janela(data_ref: date | None = None, anteriores: int = 14, futuros: int = 3):
    """Retorna lista de (ano, mes, 'YYYY-MM-01') do mais antigo ao mais novo."""
    ref = data_ref or date.today()
    base = ref.year * 12 + (ref.month - 1)
    meses = []
    for offset in range(-anteriores, futuros + 1):
        ano, mes_zero = divmod(base + offset, 12)
        mes = mes_zero + 1
        meses.append((ano, mes, f"{ano}-{mes:02d}-01"))
    return meses


def montar_status_dict(lista_status) -> dict:
    status_dict = {}
    for item in lista_status or []:
        if isinstance(item, dict):
            for k, v in item.items():
                status_dict[k] = v
                if len(k) >= 7:
                    status_dict[k[:7]] = v
    return status_dict


def estilo_status(status):
    chave = str(status).strip() if status is not None else ""
    if chave.lower() == "futuro" or chave == "5":
        chave = "Futuro"
    elif chave.capitalize() in STATUS_CORES:
        chave = chave.capitalize()

    if chave in STATUS_CORES:
        cor = STATUS_CORES[chave]
        texto_box = "F" if chave == "Futuro" else ""
    else:
        cor = ft.Colors.TRANSPARENT
        texto_box = "ND"

    conteudo = (
        ft.Text(texto_box, size=10, color=ft.Colors.BLACK, weight=ft.FontWeight.BOLD)
        if texto_box
        else None
    )
    return cor, conteudo, chave or "ND"


def formatar_moeda_br(valor, nulo: str = "R$ 0,00") -> str:
    if valor is None:
        return nulo
    try:
        num = float(valor)
    except (TypeError, ValueError):
        return nulo
    texto = f"{num:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {texto}"


class relatorioFinanceiroGrupoBase:
    LARGURA_CONTEUDO = 1000
    ALTURA_TABELA = 410
    ALTURA_CABECALHO = 46
    ALTURA_LINHA = 44

    LARGURA_MATRICULA = 70
    LARGURA_ASSOCIADO = 200
    LARGURA_VALOR = 86
    LARGURA_DIVIDA = 90
    LARGURA_ACOES = 36
    LARGURA_MES = 38
    ESPACO_MES = 4

    def __init__(self, page: ft.Page):
        self.page = page

        if not getattr(self.page, "locale_configuration", None):
            self.page.locale_configuration = ft.LocaleConfiguration(
                supported_locales=[ft.Locale("pt", "BR"), ft.Locale("pt")],
                current_locale=ft.Locale("pt", "BR"),
            )

        self.dados: list[dict] = []
        self.meses = gerar_meses_janela(date.today(), anteriores=14, futuros=3)
        self.bloco_meses: ft.Row | None = None
        self._erro_inicial: str | None = None

        self.dropdown_nucleo = ft.Dropdown(
            label="Núcleo",
            width=260,
            on_change=self.ao_selecionar_nucleo,
        )
        self.dropdown_grupo = ft.Dropdown(
            label="Grupo",
            width=280,
            on_change=self.ao_selecionar_grupo,
        )
        self.texto_resumo = ft.Text("", size=13, color=ft.Colors.GREY_700, italic=True)

        self.montar_layout()

    def _atualizar(self, controle):
        if controle is not None and getattr(controle, "page", None) is not None:
            controle.update()

    # ── Navegação ──────────────────────────────────────────────────────────
    def botoes_acoes(self, acao):
        if acao == "voltar":
            retorno = (
                self.page.voltar_dados["endereco"][-1]
                if self.page.voltar_dados["endereco"]
                else "/relatorio_financeiro"
            )
            voltar_dados = (
                self.page.voltar_dados["dados_pagina"][-1]
                if self.page.voltar_dados["dados_pagina"]
                else None
            )
            if voltar_dados:
                for chave, valor in voltar_dados.items():
                    self.page.session.set(chave, valor)

            if self.page.voltar_dados["endereco"]:
                self.page.voltar_dados["endereco"].pop()
            if self.page.voltar_dados["dados_pagina"]:
                self.page.voltar_dados["dados_pagina"].pop()

            self.page.go(retorno)

    def abrir_matricula(self, matricula_id):
        if matricula_id is None or str(matricula_id).strip() == "":
            return
        self.page.voltar_dados["endereco"].append(self.page.route)
        self.page.voltar_dados["dados_pagina"].append(
            {
                "rel_fin_grupo_nucleo_id": self.dropdown_nucleo.value,
                "rel_fin_grupo_grupo_id": self.dropdown_grupo.value,
                "id": self.page.session.get("id"),
            }
        )
        self.page.avancar_dados.update({"matricula_id": int(matricula_id)})
        self.page.session.set("id", str(int(matricula_id)))
        self.page.go("/matricula")

    def abrir_pagamento(self, matricula_id):
        if matricula_id is None or str(matricula_id).strip() == "":
            return
        janelaPagamento(
            self.page,
            int(matricula_id),
            ao_salvar=self._ao_salvar_pagamento,
        )

    def _ao_salvar_pagamento(self, _novo_financeiro=None):
        grupo_id = self.dropdown_grupo.value
        if grupo_id:
            self.dados = self._buscar_resumo_grupo(int(grupo_id))
            self._renderizar_tabela()

    def _rolar_meses_para_direita(self):
        if self.bloco_meses is not None and getattr(self.bloco_meses, "page", None) is not None:
            try:
                self.bloco_meses.scroll_to(offset=-1, duration=0)
            except Exception:
                pass

    # ── Consultas RPC ──────────────────────────────────────────────────────
    def _registrar_erro(self, msg: str, exibir_aviso: bool = True):
        if exibir_aviso:
            aviso(self.page, msg)
        else:
            self._erro_inicial = msg

    def carregar_nucleos_e_restaurar(self, exibir_aviso: bool = True):
        try:
            resposta = self.page.cliente.rpc(
                "obter_opcoes", {"idx": 22, "p_filtro": None}
            ).execute()
            nucleos = resposta.data or []
        except Exception as ex:
            nucleos = []
            self._registrar_erro(f"Erro ao carregar núcleos: {ex}", exibir_aviso)

        self.dropdown_nucleo.options = [
            ft.dropdown.Option(key=str(n["id"]), text=n["opcao"]) for n in nucleos
        ]

        # Limpa eventual matricula_id residual deixado ao voltar de /matricula
        self.page.avancar_dados.pop("matricula_id", None)

        if "nucleo_id" in self.page.avancar_dados:
            saved_nucleo_id = self.page.avancar_dados.pop("nucleo_id")
        else:
            saved_nucleo_id = self.page.session.get("rel_fin_grupo_nucleo_id")

        if "grupo_id" in self.page.avancar_dados:
            saved_grupo_id = self.page.avancar_dados.pop("grupo_id")
        else:
            saved_grupo_id = self.page.session.get("rel_fin_grupo_grupo_id")

        if saved_nucleo_id is not None and str(saved_nucleo_id) != "":
            nucleo_key = str(saved_nucleo_id)
            chaves_nucleos = {o.key for o in self.dropdown_nucleo.options}
            if nucleo_key in chaves_nucleos:
                self.dropdown_nucleo.value = nucleo_key
                self.page.session.set("rel_fin_grupo_nucleo_id", nucleo_key)
                grupos = self._buscar_grupos(int(nucleo_key), exibir_aviso)
                self.dropdown_grupo.options = [
                    ft.dropdown.Option(key=str(g["id"]), text=g["opcao"]) for g in grupos
                ]

                if saved_grupo_id is not None and str(saved_grupo_id) != "":
                    grupo_key = str(saved_grupo_id)
                    chaves_grupos = {o.key for o in self.dropdown_grupo.options}
                    if grupo_key in chaves_grupos:
                        self.dropdown_grupo.value = grupo_key
                        self.page.session.set("rel_fin_grupo_grupo_id", grupo_key)
                        self.dados = self._buscar_resumo_grupo(
                            int(grupo_key), exibir_aviso
                        )
                    else:
                        self.dropdown_grupo.value = None
                        self.page.session.set("rel_fin_grupo_grupo_id", None)
                        self.dados = []
                else:
                    self.dropdown_grupo.value = None
                    self.page.session.set("rel_fin_grupo_grupo_id", None)
                    self.dados = []
            else:
                self._limpar_estado_sessao()
        else:
            self._limpar_estado_sessao()

        self._renderizar_tabela()
        self._atualizar(self.dropdown_nucleo)
        self._atualizar(self.dropdown_grupo)

    def _limpar_estado_sessao(self):
        self.dropdown_nucleo.value = None
        self.dropdown_grupo.options = []
        self.dropdown_grupo.value = None
        self.page.session.set("rel_fin_grupo_nucleo_id", None)
        self.page.session.set("rel_fin_grupo_grupo_id", None)
        self.dados = []

    def _buscar_grupos(self, nucleo_id: int, exibir_aviso: bool = True) -> list[dict]:
        try:
            resposta = self.page.cliente.rpc(
                "obter_opcoes", {"idx": 39, "p_filtro": nucleo_id}
            ).execute()
            return resposta.data or []
        except Exception as ex:
            self._registrar_erro(f"Erro ao carregar grupos: {ex}", exibir_aviso)
            return []

    def _buscar_resumo_grupo(self, grupo_id: int, exibir_aviso: bool = True) -> list[dict]:
        try:
            resposta = self.page.cliente.rpc(
                "resumo_financeiro_grupo", {"p_grupo_id": int(grupo_id)}
            ).execute()
            return resposta.data or []
        except Exception as ex:
            self._registrar_erro(f"Erro ao consultar resumo do grupo: {ex}", exibir_aviso)
            return []

    # ── Eventos dos dropdowns ──────────────────────────────────────────────
    def ao_selecionar_nucleo(self, e):
        nucleo_id = self.dropdown_nucleo.value
        self.page.session.set("rel_fin_grupo_nucleo_id", nucleo_id)
        self.page.session.set("rel_fin_grupo_grupo_id", None)
        self.dropdown_grupo.value = None
        self.dados = []

        if nucleo_id:
            grupos = self._buscar_grupos(int(nucleo_id))
            self.dropdown_grupo.options = [
                ft.dropdown.Option(key=str(g["id"]), text=g["opcao"]) for g in grupos
            ]
        else:
            self.dropdown_grupo.options = []

        self._atualizar(self.dropdown_grupo)
        self._renderizar_tabela()

    def ao_selecionar_grupo(self, e):
        grupo_id = self.dropdown_grupo.value
        self.page.session.set("rel_fin_grupo_grupo_id", grupo_id)
        if grupo_id:
            self.dados = self._buscar_resumo_grupo(int(grupo_id))
        else:
            self.dados = []
        self._renderizar_tabela()

    # ── Renderização da tabela ─────────────────────────────────────────────
    def _mensagem_centralizada(self, texto: str) -> ft.Container:
        return ft.Container(
            content=ft.Text(
                texto,
                size=14,
                italic=True,
                color=ft.Colors.GREY_600,
                text_align=ft.TextAlign.CENTER,
            ),
            alignment=ft.alignment.center,
            expand=True,
        )

    def _montar_legenda(self) -> ft.Row:
        itens = [
            ("Pago", ft.Colors.GREEN_400, ""),
            ("Atrasado", ft.Colors.RED_400, ""),
            ("Aberto", ft.Colors.AMBER_400, ""),
            ("Renegociado", ft.Colors.PURPLE_400, ""),
            ("Futuro", ft.Colors.WHITE, "F"),
            ("Sem dado", ft.Colors.TRANSPARENT, "ND"),
        ]
        controles = []
        for rotulo, cor, texto_box in itens:
            quadrado = ft.Container(
                width=18,
                height=18,
                bgcolor=cor,
                border=ft.border.all(1, ft.Colors.GREY_400),
                border_radius=3,
                alignment=ft.alignment.center,
                content=(
                    ft.Text(
                        texto_box,
                        size=8,
                        color=ft.Colors.BLACK,
                        weight=ft.FontWeight.BOLD,
                    )
                    if texto_box
                    else None
                ),
            )
            controles.append(
                ft.Row(
                    [quadrado, ft.Text(rotulo, size=11, color=ft.Colors.GREY_800)],
                    spacing=4,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                )
            )
        return ft.Row(
            controles,
            spacing=14,
            alignment=ft.MainAxisAlignment.START,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

    def _montar_cabecalho_meses(self) -> ft.Container:
        hoje = date.today()
        tem_janeiro = any(m == 1 for _, m, _ in self.meses)
        celulas = []
        for idx, (ano, mes, _) in enumerate(self.meses):
            mostrar_ano = (mes == 1) if tem_janeiro else (idx == 0)
            eh_atual = ano == hoje.year and mes == hoje.month
            celulas.append(
                ft.Container(
                    width=self.LARGURA_MES,
                    height=self.ALTURA_CABECALHO,
                    alignment=ft.alignment.center,
                    bgcolor=ft.Colors.GREEN_100 if eh_atual else None,
                    border_radius=4 if eh_atual else 0,
                    content=ft.Column(
                        [
                            ft.Text(
                                str(ano) if mostrar_ano else "",
                                size=9,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.GREY_700,
                                no_wrap=True,
                            ),
                            ft.Text(
                                MESES_STR[mes],
                                size=11,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.GREEN_900 if eh_atual else ft.Colors.BLACK87,
                                no_wrap=True,
                            ),
                        ],
                        spacing=1,
                        alignment=ft.MainAxisAlignment.CENTER,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

        return ft.Container(
            height=self.ALTURA_CABECALHO,
            bgcolor=ft.Colors.GREY_300,
            padding=ft.padding.symmetric(horizontal=6),
            content=ft.Row(celulas, spacing=self.ESPACO_MES),
        )

    def _renderizar_tabela(self):
        if not self.dropdown_grupo.value:
            self.texto_resumo.value = ""
            self.container_tabela.content = self._mensagem_centralizada(
                "Selecione um núcleo e um grupo para visualizar o relatório."
            )
            self._atualizar(self.texto_resumo)
            self._atualizar(self.container_tabela)
            return

        if not self.dados:
            self.texto_resumo.value = "0 matrículas"
            self.container_tabela.content = self._mensagem_centralizada(
                "Nenhuma matrícula encontrada para este grupo."
            )
            self._atualizar(self.texto_resumo)
            self._atualizar(self.container_tabela)
            return

        itens_ordenados = sorted(
            self.dados,
            key=lambda x: str(x.get("matricula") or "").lower(),
        )
        total_divida = sum(float(x.get("divida") or 0) for x in itens_ordenados)
        self.texto_resumo.value = (
            f"{len(itens_ordenados)} matrículas  •  Dívida total: {formatar_moeda_br(total_divida)}"
        )

        # Cabeçalhos fixos (esquerda e direita) + cabeçalho rolável (meses)
        cab_esq = ft.Container(
            height=self.ALTURA_CABECALHO,
            bgcolor=ft.Colors.GREY_300,
            padding=ft.padding.symmetric(horizontal=8),
            border_radius=ft.border_radius.only(top_left=6),
            content=ft.Row(
                [
                    ft.Text(
                        "Matrícula",
                        width=self.LARGURA_MATRICULA,
                        size=12,
                        weight=ft.FontWeight.BOLD,
                    ),
                    ft.Text(
                        "Primeiro Associado",
                        width=self.LARGURA_ASSOCIADO,
                        size=12,
                        weight=ft.FontWeight.BOLD,
                    ),
                    ft.Text(
                        "Valor",
                        width=self.LARGURA_VALOR,
                        size=12,
                        weight=ft.FontWeight.BOLD,
                        text_align=ft.TextAlign.RIGHT,
                    ),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )
        cab_meses = self._montar_cabecalho_meses()
        cab_dir = ft.Container(
            height=self.ALTURA_CABECALHO,
            bgcolor=ft.Colors.GREY_300,
            padding=ft.padding.symmetric(horizontal=8),
            border_radius=ft.border_radius.only(top_right=6),
            content=ft.Row(
                [
                    ft.Text(
                        "Dívida",
                        width=self.LARGURA_DIVIDA,
                        size=12,
                        weight=ft.FontWeight.BOLD,
                        text_align=ft.TextAlign.RIGHT,
                    ),
                    ft.Text(
                        "Ação",
                        width=self.LARGURA_ACOES,
                        size=12,
                        weight=ft.FontWeight.BOLD,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )

        linhas_esq = [cab_esq]
        linhas_meses = [cab_meses]
        linhas_dir = [cab_dir]

        def _envolver_duplo_clique(controle, matricula_id):
            if matricula_id is None:
                return controle
            return ft.GestureDetector(
                content=controle,
                mouse_cursor=ft.MouseCursor.CLICK,
                on_double_tap=lambda e, mid=matricula_id: self.abrir_matricula(mid),
            )

        hoje = date.today()
        for idx, item in enumerate(itens_ordenados):
            cor_linha = ft.Colors.WHITE if idx % 2 == 0 else ft.Colors.GREY_100
            matricula_id = item.get("matricula_id")
            matricula = str(item.get("matricula") or "")
            associado = str(item.get("primeiro_associado") or "")
            valor = item.get("valor")
            divida = float(item.get("divida") or 0)
            tooltip_info = (
                f"{associado}\nDívida: {formatar_moeda_br(divida)}\nDuplo clique para abrir matrícula"
                if divida > 0
                else f"{associado}\nDuplo clique para abrir matrícula"
            )

            linhas_esq.append(
                _envolver_duplo_clique(
                    ft.Container(
                        height=self.ALTURA_LINHA,
                        bgcolor=cor_linha,
                        padding=ft.padding.symmetric(horizontal=8),
                        border=ft.border.only(
                            bottom=ft.BorderSide(1, ft.Colors.GREY_300)
                        ),
                        tooltip=tooltip_info,
                        content=ft.Row(
                            [
                                ft.Text(
                                    matricula,
                                    width=self.LARGURA_MATRICULA,
                                    size=12,
                                    weight=ft.FontWeight.W_500,
                                    color=ft.Colors.RED_700 if divida > 0 else ft.Colors.BLACK87,
                                    no_wrap=True,
                                ),
                                ft.Text(
                                    associado,
                                    width=self.LARGURA_ASSOCIADO,
                                    size=12,
                                    color=ft.Colors.BLACK87,
                                    no_wrap=True,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                                ft.Text(
                                    formatar_moeda_br(valor, nulo="-"),
                                    width=self.LARGURA_VALOR,
                                    size=12,
                                    color=ft.Colors.BLACK87 if valor is not None else ft.Colors.GREY_500,
                                    text_align=ft.TextAlign.RIGHT,
                                    no_wrap=True,
                                ),
                            ],
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    ),
                    matricula_id,
                )
            )

            status_dict = montar_status_dict(item.get("ultimos"))
            quadrados = []
            for ano, mes, dt_str in self.meses:
                status_bruto = status_dict.get(dt_str) or status_dict.get(dt_str[:7]) or "ND"
                cor_box, conteudo_box, status_norm = estilo_status(status_bruto)
                eh_atual = ano == hoje.year and mes == hoje.month
                quadrados.append(
                    ft.Container(
                        content=conteudo_box,
                        width=self.LARGURA_MES,
                        height=30,
                        bgcolor=cor_box,
                        border=ft.border.all(
                            2 if eh_atual else 1,
                            ft.Colors.GREEN_700 if eh_atual else ft.Colors.GREY_400,
                        ),
                        border_radius=4,
                        alignment=ft.alignment.center,
                        tooltip=f"{MESES_STR[mes]}/{ano}: {status_norm}",
                    )
                )

            linhas_meses.append(
                _envolver_duplo_clique(
                    ft.Container(
                        height=self.ALTURA_LINHA,
                        bgcolor=cor_linha,
                        padding=ft.padding.symmetric(horizontal=6),
                        border=ft.border.only(
                            bottom=ft.BorderSide(1, ft.Colors.GREY_300)
                        ),
                        alignment=ft.alignment.center_left,
                        content=ft.Row(
                            quadrados,
                            spacing=self.ESPACO_MES,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    ),
                    matricula_id,
                )
            )

            linhas_dir.append(
                ft.Container(
                    height=self.ALTURA_LINHA,
                    bgcolor=cor_linha,
                    padding=ft.padding.symmetric(horizontal=8),
                    border=ft.border.only(
                        bottom=ft.BorderSide(1, ft.Colors.GREY_300)
                    ),
                    content=ft.Row(
                        [
                            _envolver_duplo_clique(
                                ft.Container(
                                    width=self.LARGURA_DIVIDA,
                                    height=self.ALTURA_LINHA,
                                    alignment=ft.alignment.center_right,
                                    tooltip=tooltip_info,
                                    content=ft.Text(
                                        formatar_moeda_br(divida),
                                        size=12,
                                        weight=ft.FontWeight.W_600 if divida > 0 else ft.FontWeight.NORMAL,
                                        color=ft.Colors.RED_700 if divida > 0 else ft.Colors.BLACK87,
                                        text_align=ft.TextAlign.RIGHT,
                                        no_wrap=True,
                                    ),
                                ),
                                matricula_id,
                            ),
                            ft.Container(
                                width=self.LARGURA_ACOES,
                                alignment=ft.alignment.center,
                                content=ft.ElevatedButton(
                                    "P",
                                    width=30,
                                    height=30,
                                    disabled=matricula_id is None,
                                    tooltip="Pagamento de mensalidades",
                                    style=ft.ButtonStyle(
                                        padding=ft.padding.all(0),
                                    ),
                                    on_click=lambda e, mid=matricula_id: self.abrir_pagamento(mid),
                                ),
                            ),
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

        bloco_esq = ft.Column(linhas_esq, spacing=0)
        bloco_dir = ft.Column(linhas_dir, spacing=0)
        self.bloco_meses = ft.Row(
            [ft.Column(linhas_meses, spacing=0)],
            scroll=ft.ScrollMode.AUTO,
            auto_scroll=True,
            expand=True,
        )

        grade = ft.Row(
            [bloco_esq, self.bloco_meses, bloco_dir],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.START,
        )

        self.container_tabela.content = ft.Column(
            [
                ft.Column([grade], scroll=ft.ScrollMode.AUTO, expand=True),
                ft.Container(
                    content=self._montar_legenda(),
                    padding=ft.padding.only(top=8),
                ),
            ],
            spacing=0,
            expand=True,
        )
        self._atualizar(self.texto_resumo)
        self._atualizar(self.container_tabela)
        self._rolar_meses_para_direita()

    # ── Layout principal ───────────────────────────────────────────────────
    def montar_linha_botoes(self):
        return ft.Column([
            ft.Container(
                height=60,
                width=self.LARGURA_CONTEUDO,
                bgcolor=ft.Colors.GREY_200,
                border_radius=10,
                padding=10,
                content=ft.Row(
                    [
                        ft.ElevatedButton(
                            "Voltar",
                            width=100,
                            on_click=lambda e: self.botoes_acoes("voltar"),
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.END,
                    spacing=20,
                ),
            )
        ])

    def montar_layout(self):
        # 1️⃣ Cabeçalho
        cabecalho = ft.Row(
            [
                ft.Text("☰", size=24),
                ft.Text("SPG ABIO", size=24, weight="bold"),
                ft.Text(
                    "— Relatório Financeiro por Grupo",
                    size=20,
                    color=ft.Colors.GREY_700,
                ),
            ],
            alignment=ft.MainAxisAlignment.START,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=15,
        )

        # 2️⃣ Filtros (Núcleo e Grupo, como no relatório técnico)
        filtros = ft.Container(
            height=100,
            width=self.LARGURA_CONTEUDO,
            bgcolor=ft.Colors.GREY_200,
            border_radius=10,
            padding=20,
            content=ft.Row(
                [
                    self.dropdown_nucleo,
                    self.dropdown_grupo,
                    ft.Container(expand=True),
                    self.texto_resumo,
                ],
                spacing=20,
                alignment=ft.MainAxisAlignment.START,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )

        # 3️⃣ Tabela com status mensal (14 anteriores + atual + 3 futuros)
        self.container_tabela = ft.Container(
            height=self.ALTURA_TABELA,
            width=self.LARGURA_CONTEUDO,
            bgcolor=ft.Colors.GREY_200,
            border_radius=10,
            padding=15,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
        )

        # 4️⃣ Botões
        linha_botoes = self.montar_linha_botoes()

        # Carga inicial antes de page.add() para evitar remoções imediatas no flet-web
        self._erro_inicial = None
        self.carregar_nucleos_e_restaurar(exibir_aviso=False)

        self.page.add(
            ft.Row(
                [
                    ft.Column(
                        [
                            cabecalho,
                            filtros,
                            self.container_tabela,
                            linha_botoes,
                        ],
                        spacing=20,
                        alignment=ft.MainAxisAlignment.START,
                        horizontal_alignment=ft.CrossAxisAlignment.START,
                    )
                ],
                spacing=20,
                alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.START,
            )
        )

        self._rolar_meses_para_direita()

        if self._erro_inicial:
            aviso(self.page, self._erro_inicial)


def iniciar_relatorio_financeiro_grupo():
    def main(page: ft.Page):
        from escudo_supabase import login_supabase

        page.cliente = login_supabase()
        page.avancar_dados = {}
        page.voltar_dados = {"endereco": [], "dados_pagina": []}

        relatorioFinanceiroGrupoBase(page)

    return main


if __name__ == "__main__":
    ft.app(target=iniciar_relatorio_financeiro_grupo())
