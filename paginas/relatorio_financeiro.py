import calendar
from datetime import date, datetime
import flet as ft
from escudo_supabase import aviso
from formatar_campos import aplicarMascara


def subtrair_meses(data_ref: date, meses: int) -> date:
    """Subtrai uma quantidade de meses preservando validade do dia."""
    ano = data_ref.year
    mes = data_ref.month - meses
    while mes <= 0:
        mes += 12
        ano -= 1
    ultimo_dia = calendar.monthrange(ano, mes)[1]
    dia = min(data_ref.day, ultimo_dia)
    return date(ano, mes, dia)


def formatar_numero_br(valor: float, casas: int = 2) -> str:
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def formatar_valor_kpi(valor, meta: dict | None = None, precisao_taxa: int = 1) -> str:
    if valor is None:
        return "-"
    try:
        num = float(valor)
    except (TypeError, ValueError):
        return str(valor)

    unidade = (meta or {}).get("unidade", "")
    if unidade == "R$":
        return f"R$ {formatar_numero_br(num, 2)}"
    if unidade == "%":
        return f"{formatar_numero_br(num * 100, precisao_taxa)}%"
    if num.is_integer():
        return formatar_numero_br(num, 0)
    return formatar_numero_br(num, 2)


def ordenar_kpis(metadados: dict) -> list[tuple[str, dict]]:
    return sorted(
        (metadados or {}).items(),
        key=lambda item: (
            (item[1] or {}).get("ordem", 999),
            (item[1] or {}).get("rotulo", item[0]),
        ),
    )


def kpi_eh_negativo(meta: dict | None) -> bool:
    polaridade = str((meta or {}).get("polaridade") or "").strip().lower()
    return polaridade == "negativo"


class relatorioFinanceiroBase:
    LARGURA_CONTEUDO = 1000
    ESPACO_PAINEIS = 20
    LARGURA_PAINEL = (LARGURA_CONTEUDO - ESPACO_PAINEIS) // 2  # 490
    ALTURA_PAINEL = 420
    LARGURA_ROTULO = 132
    LARGURA_MAX_BARRA = 180
    LARGURA_VALOR = 96

    def __init__(self, page: ft.Page):
        self.page = page

        if not getattr(self.page, "locale_configuration", None):
            self.page.locale_configuration = ft.LocaleConfiguration(
                supported_locales=[ft.Locale("pt", "BR"), ft.Locale("pt")],
                current_locale=ft.Locale("pt", "BR"),
            )

        hoje = date.today()
        self.data_inicio: date = subtrair_meses(hoje, 6)
        self.data_fim: date = hoje

        self.mascara_data = aplicarMascara("data")
        self.metadados: dict = {}
        self.dados_nucleos: list[dict] = []
        self.dados_grupos: list[dict] = []
        self.kpi_selecionado: str | None = None
        self.nucleo_selecionado_id: int | None = None
        self.nucleo_selecionado_nome: str | None = None

        estado_salvo = self.page.session.get("rel_fin_estado")
        if isinstance(estado_salvo, dict):
            self.page.session.set("rel_fin_estado", None)
            try:
                if estado_salvo.get("data_inicio"):
                    self.data_inicio = date.fromisoformat(estado_salvo["data_inicio"])
                if estado_salvo.get("data_fim"):
                    self.data_fim = date.fromisoformat(estado_salvo["data_fim"])
            except ValueError:
                pass
            self.kpi_selecionado = estado_salvo.get("kpi_selecionado")
            self.nucleo_selecionado_id = estado_salvo.get("nucleo_selecionado_id")
            self.nucleo_selecionado_nome = estado_salvo.get("nucleo_selecionado_nome")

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
                else "/dashboard"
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
        elif acao == "detalhes":
            self.ir_para_detalhes_grupo()

    def ir_para_detalhes_grupo(self, grupo_id: int | None = None):
        estado = {
            "data_inicio": self.data_inicio.strftime("%Y-%m-%d"),
            "data_fim": self.data_fim.strftime("%Y-%m-%d"),
            "kpi_selecionado": self.kpi_selecionado,
            "nucleo_selecionado_id": self.nucleo_selecionado_id,
            "nucleo_selecionado_nome": self.nucleo_selecionado_nome,
        }
        self.page.voltar_dados["endereco"].append(self.page.route)
        self.page.voltar_dados["dados_pagina"].append({"rel_fin_estado": estado})
        self.page.avancar_dados.update(
            {
                "nucleo_id": self.nucleo_selecionado_id,
                "grupo_id": grupo_id,
            }
        )
        self.page.go("/relatorio_financeiro_grupo")

    # ── Consulta RPC ───────────────────────────────────────────────────────
    def consultar_rpc(self, nucleo_id: int | None = None) -> dict:
        params = {
            "p_inicio": self.data_inicio.strftime("%Y-%m-%d"),
            "p_fim": self.data_fim.strftime("%Y-%m-%d"),
        }
        if nucleo_id is not None:
            params["p_nucleo_id"] = int(nucleo_id)
        resposta = self.page.cliente.rpc("resumo_kpis_financeiros", params).execute()
        return resposta.data or {}

    def carregar_dados_nucleos(self, mostrar_loading: bool = True, exibir_aviso: bool = True):
        if mostrar_loading and getattr(self.container_nucleos, "page", None) is not None:
            self.container_nucleos.content = self._indicador_carregamento()
            self._atualizar(self.container_nucleos)

        try:
            resultado = self.consultar_rpc(nucleo_id=None)
        except Exception as ex:
            self.dados_nucleos = []
            self.container_nucleos.content = self._mensagem_centralizada(
                "Erro ao carregar dados dos núcleos."
            )
            self._atualizar(self.container_nucleos)
            msg = f"Erro ao consultar resumo financeiro: {ex}"
            if exibir_aviso:
                aviso(self.page, msg)
            else:
                self._erro_inicial = msg
            return

        self.metadados = resultado.get("metadados") or {}
        self.dados_nucleos = resultado.get("dados") or []

        kpis_ordenados = ordenar_kpis(self.metadados)
        self.dropdown_kpi.options = [
            ft.dropdown.Option(key=chave, text=meta.get("rotulo", chave))
            for chave, meta in kpis_ordenados
        ]
        chaves_validas = [chave for chave, _ in kpis_ordenados]
        if self.kpi_selecionado not in chaves_validas:
            self.kpi_selecionado = chaves_validas[0] if chaves_validas else None
        self.dropdown_kpi.value = self.kpi_selecionado
        self._atualizar_descricao_kpi()
        self._atualizar(self.dropdown_kpi)
        self._atualizar(self.texto_descricao_kpi)

        nucleo_ainda_existe = any(
            self._extrair_nucleo_id(item) == self.nucleo_selecionado_id
            for item in self.dados_nucleos
        )

        if self.nucleo_selecionado_id is not None and not nucleo_ainda_existe:
            self.nucleo_selecionado_id = None
            self.nucleo_selecionado_nome = None
            self.dados_grupos = []
            self.container_grupos.content = None
            self._atualizar(self.container_grupos)

        self.renderizar_grafico_nucleos()

        if self.nucleo_selecionado_id is not None and nucleo_ainda_existe:
            self.carregar_dados_grupos(
                self.nucleo_selecionado_id,
                self.nucleo_selecionado_nome,
                mostrar_loading=mostrar_loading,
                exibir_aviso=exibir_aviso,
            )

    def carregar_dados_grupos(
        self,
        nucleo_id: int,
        nucleo_nome: str,
        mostrar_loading: bool = True,
        exibir_aviso: bool = True,
    ):
        if mostrar_loading and getattr(self.container_grupos, "page", None) is not None:
            self.container_grupos.content = self._indicador_carregamento()
            self._atualizar(self.container_grupos)

        try:
            resultado = self.consultar_rpc(nucleo_id=nucleo_id)
        except Exception as ex:
            self.dados_grupos = []
            self.container_grupos.content = self._mensagem_centralizada(
                "Erro ao carregar dados dos grupos."
            )
            self._atualizar(self.container_grupos)
            msg = f"Erro ao consultar grupos do núcleo {nucleo_nome}: {ex}"
            if exibir_aviso:
                aviso(self.page, msg)
            else:
                self._erro_inicial = msg
            return

        if resultado.get("metadados") and not self.metadados:
            self.metadados = resultado["metadados"]
        self.dados_grupos = resultado.get("dados") or []
        self.renderizar_grafico_grupos()

    # ── Eventos de filtros ─────────────────────────────────────────────────
    def ao_selecionar_kpi(self, e):
        self.kpi_selecionado = self.dropdown_kpi.value
        self._atualizar_descricao_kpi()
        self._atualizar(self.texto_descricao_kpi)
        self.renderizar_grafico_nucleos()
        if self.nucleo_selecionado_id is not None:
            self.renderizar_grafico_grupos()

    def _atualizar_descricao_kpi(self):
        meta = self.metadados.get(self.kpi_selecionado or "", {})
        self.texto_descricao_kpi.value = meta.get("descricao", "")

    def _obter_campo_e_picker(self, tipo: str):
        if tipo == "inicio":
            return self.input_data_inicio, self.date_picker_inicio, self.data_inicio
        return self.input_data_fim, self.date_picker_fim, self.data_fim

    def abrir_date_picker(self, tipo: str):
        campo, picker, data_atual = self._obter_campo_e_picker(tipo)
        try:
            dt = datetime.strptime((campo.value or "").strip(), "%d/%m/%Y")
            picker.value = dt
        except ValueError:
            picker.value = datetime(data_atual.year, data_atual.month, data_atual.day)
        picker.open = True
        self.page.update()

    def ao_selecionar_date_picker(self, tipo: str, e):
        campo, picker, _ = self._obter_campo_e_picker(tipo)
        val = picker.value
        if not val:
            return
        if isinstance(val, datetime):
            nova_data = val.date()
        elif isinstance(val, date):
            nova_data = val
        elif isinstance(val, str):
            try:
                nova_data = datetime.fromisoformat(val).date()
            except ValueError:
                return
        else:
            return

        if not self._aplicar_nova_data(tipo, nova_data):
            return
        campo.value = nova_data.strftime("%d/%m/%Y")
        self._atualizar(campo)

    def ao_digitar_data(self, tipo: str, e):
        self.mascara_data.on_change(e)
        val = (e.control.value or "").strip()
        if len(val) == 10:
            try:
                nova_data = datetime.strptime(val, "%d/%m/%Y").date()
            except ValueError:
                return
            self._aplicar_nova_data(tipo, nova_data)

    def ao_confirmar_data(self, tipo: str, e):
        campo, _, data_atual = self._obter_campo_e_picker(tipo)
        val = (campo.value or "").strip()
        if len(val) == 10:
            try:
                nova_data = datetime.strptime(val, "%d/%m/%Y").date()
                if self._aplicar_nova_data(tipo, nova_data):
                    return
            except ValueError:
                pass
        campo.value = data_atual.strftime("%d/%m/%Y")
        self._atualizar(campo)

    def _aplicar_nova_data(self, tipo: str, nova_data: date) -> bool:
        campo, _, data_atual = self._obter_campo_e_picker(tipo)
        if nova_data == data_atual:
            return True

        novo_inicio = nova_data if tipo == "inicio" else self.data_inicio
        novo_fim = nova_data if tipo == "fim" else self.data_fim

        if novo_inicio > novo_fim:
            campo.value = data_atual.strftime("%d/%m/%Y")
            self._atualizar(campo)
            aviso(self.page, "A data inicial não pode ser posterior à data final.")
            return False

        self.data_inicio = novo_inicio
        self.data_fim = novo_fim
        self.carregar_dados_nucleos()
        return True

    # ── Seleção de núcleo ──────────────────────────────────────────────────
    def _extrair_nucleo_id(self, item: dict):
        nid = item.get("nucleo_id")
        return nid if nid is not None else item.get("id")

    def ao_clicar_nucleo(self, nucleo_id: int, nucleo_nome: str):
        if nucleo_id == self.nucleo_selecionado_id:
            self.limpar_selecao_nucleo()
            return
        self.nucleo_selecionado_id = nucleo_id
        self.nucleo_selecionado_nome = nucleo_nome
        self.renderizar_grafico_nucleos()
        self.carregar_dados_grupos(nucleo_id, nucleo_nome)

    def limpar_selecao_nucleo(self, e=None):
        self.nucleo_selecionado_id = None
        self.nucleo_selecionado_nome = None
        self.dados_grupos = []
        self.container_grupos.content = None
        self._atualizar(self.container_grupos)
        self.renderizar_grafico_nucleos()

    # ── Renderização dos gráficos ──────────────────────────────────────────
    def _indicador_carregamento(self) -> ft.Container:
        return ft.Container(
            content=ft.ProgressRing(),
            alignment=ft.alignment.center,
            expand=True,
        )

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

    def renderizar_grafico_nucleos(self):
        meta = self.metadados.get(self.kpi_selecionado or "", {})
        rotulo = meta.get("rotulo", "KPI")
        self.container_nucleos.content = self._montar_grafico_barras_horizontais(
            titulo=f"{rotulo} por núcleo",
            itens=self.dados_nucleos,
            interativo=True,
            dica="Clique em um núcleo para detalhar os grupos",
            mensagem_vazia="Sem dados para o período selecionado.",
        )
        self._atualizar(self.container_nucleos)

    def renderizar_grafico_grupos(self):
        if self.nucleo_selecionado_id is None:
            self.container_grupos.content = None
            self._atualizar(self.container_grupos)
            return
        nome = self.nucleo_selecionado_nome or f"Núcleo {self.nucleo_selecionado_id}"
        self.container_grupos.content = self._montar_grafico_barras_horizontais(
            titulo=f"{nome} — por grupo",
            itens=self.dados_grupos,
            interativo=False,
            dica="Duplo clique em um grupo para ver detalhes",
            on_limpar=self.limpar_selecao_nucleo,
            on_duplo_clique=lambda gid, _nome: self.ir_para_detalhes_grupo(grupo_id=gid),
            mensagem_vazia="Sem grupos para o período selecionado.",
        )
        self._atualizar(self.container_grupos)

    def _montar_grafico_barras_horizontais(
        self,
        titulo: str,
        itens: list[dict],
        interativo: bool = False,
        dica: str | None = None,
        on_limpar=None,
        on_duplo_clique=None,
        mensagem_vazia: str = "Sem dados.",
    ) -> ft.Column:
        kpi = self.kpi_selecionado
        meta = self.metadados.get(kpi or "", {})
        eh_negativo = kpi_eh_negativo(meta)

        cor_barra_padrao = ft.Colors.ORANGE_600 if eh_negativo else ft.Colors.GREEN_600
        cor_barra_sel = ft.Colors.DEEP_ORANGE_800 if eh_negativo else ft.Colors.GREEN_900
        cor_fundo_sel = ft.Colors.ORANGE_50 if eh_negativo else ft.Colors.GREEN_50
        cor_borda_sel = ft.Colors.ORANGE_400 if eh_negativo else ft.Colors.GREEN_400

        cabecalho_controls = [
            ft.Text(
                titulo,
                size=15,
                weight=ft.FontWeight.BOLD,
                color=ft.Colors.BLACK87,
                overflow=ft.TextOverflow.ELLIPSIS,
                no_wrap=True,
                expand=True,
            )
        ]
        if on_limpar is not None:
            cabecalho_controls.append(
                ft.IconButton(
                    icon=ft.Icons.CLOSE,
                    icon_size=18,
                    tooltip="Limpar seleção",
                    on_click=on_limpar,
                )
            )

        topo = [
            ft.Row(
                cabecalho_controls,
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
        ]

        sub_itens = []
        if meta.get("agregacao") == "sum" and itens and kpi:
            soma = sum(float(item.get(kpi) or 0) for item in itens)
            sub_itens.append(
                ft.Text(
                    f"Total: {formatar_valor_kpi(soma, meta)}",
                    size=12,
                    weight=ft.FontWeight.BOLD,
                    color=ft.Colors.GREY_800,
                )
            )
        if dica:
            sub_itens.append(
                ft.Text(
                    dica,
                    size=11,
                    italic=True,
                    color=ft.Colors.GREY_600,
                )
            )
        if sub_itens:
            topo.append(
                ft.Row(
                    sub_itens,
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                )
            )

        if not kpi or not itens:
            return ft.Column(
                topo + [self._mensagem_centralizada(mensagem_vazia)],
                spacing=8,
                expand=True,
            )

        def _valor_num(item: dict) -> float:
            try:
                return float(item.get(kpi) or 0)
            except (TypeError, ValueError):
                return 0.0

        itens_ordenados = sorted(
            itens,
            key=lambda x: (-_valor_num(x), str(x.get("nome") or "").lower()),
        )
        max_valor = max((max(0.0, _valor_num(x)) for x in itens_ordenados), default=0.0)

        linhas = []
        for item in itens_ordenados:
            nome = str(item.get("nome") or "Sem nome")
            item_id = self._extrair_nucleo_id(item) if interativo else item.get("id")
            valor_bruto = item.get(kpi)
            valor_num = _valor_num(item)
            largura_barra = (
                0
                if max_valor <= 0 or valor_num <= 0
                else max(2, (valor_num / max_valor) * self.LARGURA_MAX_BARRA)
            )

            selecionado = interativo and (item_id == self.nucleo_selecionado_id)
            cor_barra = cor_barra_sel if selecionado else cor_barra_padrao
            valor_str = formatar_valor_kpi(valor_bruto, meta, precisao_taxa=1)
            valor_tooltip = formatar_valor_kpi(valor_bruto, meta, precisao_taxa=2)

            barra = ft.Stack(
                [
                    ft.Container(
                        width=self.LARGURA_MAX_BARRA,
                        height=22,
                        bgcolor=ft.Colors.GREY_300,
                        border_radius=4,
                    ),
                    ft.Container(
                        width=largura_barra,
                        height=22,
                        bgcolor=cor_barra,
                        border_radius=4,
                    ),
                ],
                width=self.LARGURA_MAX_BARRA,
                height=22,
            )

            linha_conteudo = ft.Row(
                [
                    ft.Text(
                        nome,
                        width=self.LARGURA_ROTULO,
                        size=12,
                        weight=ft.FontWeight.BOLD if selecionado else ft.FontWeight.NORMAL,
                        color=cor_barra_sel if selecionado else ft.Colors.BLACK87,
                        no_wrap=True,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    barra,
                    ft.Text(
                        valor_str,
                        width=self.LARGURA_VALOR,
                        size=11,
                        weight=ft.FontWeight.BOLD if selecionado else ft.FontWeight.W_500,
                        color=ft.Colors.BLACK87,
                        text_align=ft.TextAlign.RIGHT,
                        no_wrap=True,
                    ),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )

            container_linha = ft.Container(
                content=linha_conteudo,
                padding=ft.padding.symmetric(horizontal=6, vertical=5),
                border_radius=6,
                bgcolor=cor_fundo_sel if selecionado else None,
                border=ft.border.all(1, cor_borda_sel) if selecionado else None,
                tooltip=f"{nome}: {valor_tooltip}",
                ink=interativo,
                on_click=(
                    (lambda e, nid=item_id, n=nome: self.ao_clicar_nucleo(nid, n))
                    if interativo
                    else None
                ),
            )
            if on_duplo_clique is not None:
                linhas.append(
                    ft.GestureDetector(
                        content=container_linha,
                        mouse_cursor=ft.MouseCursor.CLICK,
                        on_double_tap=lambda e, gid=item_id, n=nome: on_duplo_clique(gid, n),
                    )
                )
            else:
                linhas.append(container_linha)

        lista_barras = ft.Column(
            linhas,
            spacing=6,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

        return ft.Column(
            topo + [ft.Divider(height=6, color=ft.Colors.GREY_300), lista_barras],
            spacing=8,
            expand=True,
        )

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
                            "Detalhes",
                            width=110,
                            on_click=lambda e: self.botoes_acoes("detalhes"),
                        ),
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
                ft.Text("— Relatório Financeiro", size=20, color=ft.Colors.GREY_700),
            ],
            alignment=ft.MainAxisAlignment.START,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=15,
        )

        # DatePickers no overlay da página
        self.date_picker_inicio = ft.DatePicker(
            value=datetime(self.data_inicio.year, self.data_inicio.month, self.data_inicio.day),
            cancel_text="Cancelar",
            confirm_text="Confirmar",
            help_text="Selecione a data inicial",
            field_label_text="Digitar data",
            error_format_text="Data inválida",
            error_invalid_text="Data fora do intervalo",
            on_change=lambda e: self.ao_selecionar_date_picker("inicio", e),
        )
        self.date_picker_fim = ft.DatePicker(
            value=datetime(self.data_fim.year, self.data_fim.month, self.data_fim.day),
            cancel_text="Cancelar",
            confirm_text="Confirmar",
            help_text="Selecione a data final",
            field_label_text="Digitar data",
            error_format_text="Data inválida",
            error_invalid_text="Data fora do intervalo",
            on_change=lambda e: self.ao_selecionar_date_picker("fim", e),
        )
        self.page.overlay.extend([self.date_picker_inicio, self.date_picker_fim])

        # 2️⃣ Caixa de filtros (KPI, Data inicial, Data final)
        self.dropdown_kpi = ft.Dropdown(
            label="KPI",
            width=420,
            on_change=self.ao_selecionar_kpi,
        )
        self.input_data_inicio = ft.TextField(
            label="Data inicial",
            value=self.data_inicio.strftime("%d/%m/%Y"),
            width=185,
            text_align=ft.TextAlign.CENTER,
            keyboard_type=ft.KeyboardType.DATETIME,
            suffix=ft.IconButton(
                icon=ft.Icons.CALENDAR_MONTH,
                icon_size=18,
                tooltip="Selecionar data inicial",
                on_click=lambda _: self.abrir_date_picker("inicio"),
            ),
            on_change=lambda e: self.ao_digitar_data("inicio", e),
            on_blur=lambda e: self.ao_confirmar_data("inicio", e),
            on_submit=lambda e: self.ao_confirmar_data("inicio", e),
        )
        self.input_data_fim = ft.TextField(
            label="Data final",
            value=self.data_fim.strftime("%d/%m/%Y"),
            width=185,
            text_align=ft.TextAlign.CENTER,
            keyboard_type=ft.KeyboardType.DATETIME,
            suffix=ft.IconButton(
                icon=ft.Icons.CALENDAR_MONTH,
                icon_size=18,
                tooltip="Selecionar data final",
                on_click=lambda _: self.abrir_date_picker("fim"),
            ),
            on_change=lambda e: self.ao_digitar_data("fim", e),
            on_blur=lambda e: self.ao_confirmar_data("fim", e),
            on_submit=lambda e: self.ao_confirmar_data("fim", e),
        )
        self.texto_descricao_kpi = ft.Text(
            "",
            size=12,
            color=ft.Colors.GREY_700,
            italic=True,
        )

        filtros = ft.Container(
            width=self.LARGURA_CONTEUDO,
            bgcolor=ft.Colors.GREY_200,
            border_radius=10,
            padding=20,
            content=ft.Column(
                [
                    ft.Row(
                        [
                            self.dropdown_kpi,
                            self.input_data_inicio,
                            self.input_data_fim,
                        ],
                        spacing=20,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self.texto_descricao_kpi,
                ],
                spacing=8,
            ),
        )

        # 3️⃣ Gráficos lado a lado (núcleos à esquerda, grupos à direita em branco)
        self.container_nucleos = ft.Container(
            width=self.LARGURA_PAINEL,
            height=self.ALTURA_PAINEL,
            bgcolor=ft.Colors.GREY_200,
            border_radius=10,
            padding=20,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
        )
        self.container_grupos = ft.Container(
            width=self.LARGURA_PAINEL,
            height=self.ALTURA_PAINEL,
            bgcolor=ft.Colors.GREY_200,
            border_radius=10,
            padding=20,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            content=None,
        )

        painel_graficos = ft.Row(
            [self.container_nucleos, self.container_grupos],
            spacing=self.ESPACO_PAINEIS,
            alignment=ft.MainAxisAlignment.START,
            vertical_alignment=ft.CrossAxisAlignment.START,
        )

        # 4️⃣ Botões
        linha_botoes = self.montar_linha_botoes()

        # Carregar dados iniciais antes de page.add() para evitar
        # remoção imediata de ProgressRing no flet-web.
        self._erro_inicial = None
        self.carregar_dados_nucleos(mostrar_loading=False, exibir_aviso=False)

        # Adicionar à página
        self.page.add(
            ft.Row(
                [
                    ft.Column(
                        [
                            cabecalho,
                            filtros,
                            painel_graficos,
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

        if self._erro_inicial:
            aviso(self.page, self._erro_inicial)


def iniciar_relatorio_financeiro():
    def main(page: ft.Page):
        from escudo_supabase import login_supabase

        page.cliente = login_supabase()
        page.avancar_dados = {}
        page.voltar_dados = {"endereco": [], "dados_pagina": []}

        relatorioFinanceiroBase(page)

    return main


if __name__ == "__main__":
    ft.app(target=iniciar_relatorio_financeiro())
