import flet as ft
import asyncio
import json
from datetime import datetime
from formatar_campos import aplicarMascara
from formulario_base import campoFixo
from escudo_supabase import aviso

MASCARA_CPF_CNPJ = aplicarMascara("###.###.###-##; ##.###.###/####-##")
MASCARA_TELEFONE = aplicarMascara("(##) ####-####; (##) #####-####")
COR_MODIFICADO = "#FFF59D"
STATUS_CORES = {
    "Pago": ft.Colors.GREEN_400,
    "Atrasado": ft.Colors.RED_400,
    "Aberto": ft.Colors.AMBER_400,
    "Renegociado": ft.Colors.PURPLE_400,
    "Futuro": ft.Colors.WHITE,
}

class ColunaEsquerda:
    def __init__(self, page, dados_completos, b_salvar, b_voltar):
        self.page = page
        self.dados = dados_completos
        self.alterado = False
        self.b_salvar = b_salvar
        self.b_voltar = b_voltar
        
        self.montar_ui()
        
    def montar_ui(self):
        # --- DADOS GERAIS ---
        self.campos = {}
        
        self.campos['nome'] = campoFixo(self.page, self.dados, 'nome', largura=(0, 140), rotulo_acima=True)
        self.campos['grupo_id'] = campoFixo(self.page, self.dados, 'grupo_id', largura=(0, 360), rotulo_acima=True)

        self.campos['ta_id'] = campoFixo(self.page, self.dados, 'ta_id', largura=(0, 160), rotulo_acima=True)
        self.campos['modalidade_pag'] = campoFixo(self.page, self.dados, 'modalidade_pag', largura=(0, 180), rotulo_acima=True)
        self.campos['periodicidade'] = campoFixo(self.page, self.dados, 'periodicidade', largura=(0, 160), rotulo_acima=True)

        # Registrar dependências entre campos fixos (Observer) e monitorizar alterações
        for campo_nome, inst in self.campos.items():
            filtro = self.dados.get('campos_fixos', {}).get(campo_nome, {}).get('filtro')
            if filtro and filtro != 'id' and filtro in self.campos and filtro != campo_nome:
                self.campos[filtro].registar_dependente(inst)
                
            # Intercetar marcar_modificado para atualizar self.alterado
            def criar_intercetador(instancia):
                orig_metodo = instancia.marcar_modificado
                def novo_metodo():
                    self.alterado = True
                    orig_metodo()
                return novo_metodo
            inst.marcar_modificado = criar_intercetador(inst)
            
        linha1 = ft.Row([self.campos['nome'].campo_ui, self.campos['grupo_id'].campo_ui], spacing=20)
        linha2 = ft.Row([self.campos['ta_id'].campo_ui, self.campos['modalidade_pag'].campo_ui, self.campos['periodicidade'].campo_ui], spacing=10)

        # Carregar opções dos dropdowns via lazy load (chamado externamente após o layout estar na página)
        self._campos_a_carregar = [inst for inst in self.campos.values() if inst._precisa_carregar]
        
        # --- FINANCEIRO ---
        financeiro = self.dados.get("financeiro", {})
        
        meses_str = {
            1: "jan", 2: "fev", 3: "mar", 4: "abr", 5: "mai", 6: "jun",
            7: "jul", 8: "ago", 9: "set", 10: "out", 11: "nov", 12: "dez"
        }
        lista_status = financeiro.get("status_ultimos") or financeiro.get("status_ultimos_6") or []
        status_dict = self._montar_status_dict(lista_status)

        hoje = datetime.now()
        mes_atual = hoje.month
        ano_atual = hoje.year
        
        ano = str(ano_atual)
        
        # Gera as 8 chaves (do mais antigo pro mais novo, até mês atual + 3)
        datas_8_meses = []
        base_meses = ano_atual * 12 + (mes_atual - 1)
        for offset in range(-4, 4):
            y, m_zero = divmod(base_meses + offset, 12)
            m = m_zero + 1
            dt_str = f"{y}-{m:02d}-01"
            datas_8_meses.append((y, m, dt_str))
            
        self.meses_widgets = []
        self.box_meses_map = {}

        # Verifica se Janeiro está na sequência de 8 meses
        tem_janeiro = any(m == 1 for _, m, _ in datas_8_meses)

        for idx, (y, m, dt_str) in enumerate(datas_8_meses):
            status = status_dict.get(dt_str) or status_dict.get(dt_str[:7]) or "ND"
            mes_texto = meses_str[m]
            
            # Exibe o ano uma única vez (em Janeiro se presente, ou no primeiro mês caso contrário)
            if tem_janeiro:
                mostrar_ano = (m == 1)
            else:
                mostrar_ano = (idx == 0)

            ano_texto = str(y) if mostrar_ano else ""

            txt_ano = ft.Text(ano_texto, size=12, weight="bold", color=ft.Colors.GREY_700)
            txt_mes = ft.Text(mes_texto, weight="bold", size=14)

            cor, conteudo_box = self._estilo_status(status)
            
            box = ft.Container(
                content=conteudo_box,
                width=50, height=40, bgcolor=cor,
                border=ft.border.all(1, ft.Colors.GREY_400), alignment=ft.alignment.center, border_radius=4
            )
            self.box_meses_map[dt_str] = box
            
            col_mes = ft.Column(
                [txt_ano, txt_mes, box], 
                spacing=3, 
                horizontal_alignment=ft.CrossAxisAlignment.CENTER
            )
            self.meses_widgets.append(col_mes)
                
        self.mensalidades_row = ft.Row(self.meses_widgets, alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        
        ultimo_val = financeiro.get('ultimo_valor') or 0.0
        divida = financeiro.get('divida') or 0.0
        
        self.txt_ultimo_valor = ft.Text(self._formatar_moeda(ultimo_val), size=15, weight="bold", color=ft.Colors.GREY_900)
        caixa_ultimo_valor = ft.Row([
            ft.Text("Mensalidade:", weight="bold", size=14, color=ft.Colors.GREY_700),
            ft.Container(
                content=self.txt_ultimo_valor,
                padding=ft.padding.symmetric(horizontal=10, vertical=4),
                bgcolor=ft.Colors.GREY_300, border_radius=6
            )
        ], vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=6)

        self.txt_divida = ft.Text(
            self._formatar_moeda(divida), 
            size=15, weight="bold", 
            color=ft.Colors.RED_700 if divida > 0 else ft.Colors.GREY_900
        )
        caixa_divida = ft.Row([
            ft.Text("Dívida:", weight="bold", size=14, color=ft.Colors.GREY_700),
            ft.Container(
                content=self.txt_divida,
                padding=ft.padding.symmetric(horizontal=10, vertical=4),
                bgcolor=ft.Colors.GREY_300, border_radius=6
            )
        ], vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=6)
        
        valores_row = ft.Row(
            [caixa_ultimo_valor, caixa_divida], 
            alignment=ft.MainAxisAlignment.START, 
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=30
        )
        
        # BOTOES ACAO
        botoes = ft.Row(
            [
                ft.ElevatedButton("Pagar", disabled=False, width=110, on_click=self.abrir_pagamento),
                ft.ElevatedButton("Excluir", disabled=True, width=110),
                ft.ElevatedButton("Salvar", disabled=False, width=110, on_click=self.b_salvar),
                ft.ElevatedButton("Voltar", disabled=False, width=110, on_click=self.b_voltar),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN
        )
        
        self.conteudo = ft.Container(
            content=ft.Column([
                 ft.Text("Resumo da matrícula", size=24, weight="bold"),
                 ft.Divider(height=10),
                 linha1,
                 linha2,
                 ft.Container(height=40),  # Empurra todo o bloco de mensalidades para baixo
                 ft.Text("Mensalidades", size=20, weight="bold"),
                 valores_row,  # Valores de Mensalidade e Dívida posicionados entre o título e os blocos de meses (que contêm o ano no topo)
                 self.mensalidades_row,
                ft.Container(expand=True),
                ft.Divider(height=15),
                botoes
            ], spacing=8, expand=True),
            width=560, height=570, bgcolor=ft.Colors.GREY_200, border_radius=10, padding=20
        )
        
    def abrir_pagamento(self, e):
        id_matricula = self.dados.get('dados_fixos', {}).get('id') or self.page.session.get('id')
        janelaPagamento(self.page, id_matricula, ao_salvar=self.atualizar_financeiro)

    @staticmethod
    def _estilo_status(status):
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

        conteudo = ft.Text(texto_box, color=ft.Colors.BLACK, weight="bold") if texto_box else None
        return cor, conteudo

    @staticmethod
    def _formatar_moeda(valor):
        try:
            val_float = float(valor) if valor is not None else 0.0
        except (ValueError, TypeError):
            val_float = 0.0
        return f"R$ {val_float:.2f}".replace(".", ",")

    def atualizar_ultimo_valor(self, ultimo_valor):
        """Atualiza ultimo_valor no subdicionário financeiro e reflete na UI."""
        if not isinstance(self.dados.get("financeiro"), dict):
            self.dados["financeiro"] = {}
        self.dados["financeiro"]["ultimo_valor"] = ultimo_valor
        self.txt_ultimo_valor.value = self._formatar_moeda(ultimo_valor)
        if self.txt_ultimo_valor.page:
            self.txt_ultimo_valor.update()

    @staticmethod
    def _montar_status_dict(lista_status):
        status_dict = {}
        for item in (lista_status or []):
            if isinstance(item, dict):
                for k, v in item.items():
                    status_dict[k] = v
                    if len(k) >= 7:
                        status_dict[k[:7]] = v
        return status_dict

    def _aplicar_status_nos_meses(self, lista_status):
        status_dict = self._montar_status_dict(lista_status)
        for dt_str, box in self.box_meses_map.items():
            status = status_dict.get(dt_str) or status_dict.get(dt_str[:7]) or "ND"
            cor, conteudo_box = self._estilo_status(status)
            box.bgcolor = cor
            box.content = conteudo_box

    def atualizar_status_ultimos(self, status_ultimos):
        """Atualiza status_ultimos no subdicionário financeiro e reflete na UI."""
        if not isinstance(self.dados.get("financeiro"), dict):
            self.dados["financeiro"] = {}
        self.dados["financeiro"]["status_ultimos"] = status_ultimos
        self._aplicar_status_nos_meses(status_ultimos)
        if self.mensalidades_row.page:
            self.mensalidades_row.update()

    def atualizar_financeiro(self, novo_financeiro):
        if not novo_financeiro or not isinstance(novo_financeiro, dict):
            return

        self.dados["financeiro"] = novo_financeiro

        self.txt_ultimo_valor.value = self._formatar_moeda(novo_financeiro.get('ultimo_valor'))
        self.txt_divida.value = self._formatar_moeda(novo_financeiro.get('divida'))

        lista_status = novo_financeiro.get("status_ultimos") or novo_financeiro.get("status_ultimos_6") or []
        self._aplicar_status_nos_meses(lista_status)

        self.txt_ultimo_valor.update()
        self.txt_divida.update()
        self.mensalidades_row.update()

    def marcar_alterado(self, e):
        self.alterado = True

    def marcar_campos_salvos(self):
        """Volta todos os campos da matrícula à cor normal após guardar."""
        for inst in self.campos.values():
            inst.marcar_salvo()
        self.alterado = False

    def iniciar_lazy_load(self):
        """Deve ser chamado após o layout já estar adicionado à página."""
        if self._campos_a_carregar:
            self.page.run_task(self._carregar_opcoes_sequencialmente, self._campos_a_carregar)

    async def _carregar_opcoes_sequencialmente(self, campos):
        import asyncio
        for campo in campos:
            await asyncio.to_thread(campo.carregar_opcoes_lazy)


class ColunaDireita:
    def __init__(self, page, dados_completos, id_matricula, ao_salvar_acontecimento=None):
        self.page = page
        self.dados = dados_completos
        self.id_matricula = id_matricula
        self.ao_salvar_acontecimento = ao_salvar_acontecimento
        self.montar_ui()
        
    def montar_ui(self):
        # ABA ASSOCIADOS
        lista_associados = []
        associados_dados = self.dados.get('associados', [])
        
        for assoc in associados_dados:
            nome_assoc = assoc.get('nome', '')
            cpf_assoc = MASCARA_CPF_CNPJ.aplicar_mascara(assoc.get('cpf', ''))
            whatsapp_assoc = MASCARA_TELEFONE.aplicar_mascara(assoc.get('whatsapp', '')) or "Sem WhatsApp"
            
            item_container = ft.Container(
                content=ft.Row([
                    ft.Icon(ft.Icons.PERSON_OUTLINE, color=ft.Colors.BLUE_900, size=28),
                    ft.Column([
                        ft.Text(nome_assoc, weight="bold", size=14, overflow=ft.TextOverflow.ELLIPSIS),
                        ft.Text(f"CPF/CNPJ: {cpf_assoc} | WhatsApp: {whatsapp_assoc}", size=12, color=ft.Colors.GREY_700),
                    ], alignment=ft.MainAxisAlignment.CENTER, horizontal_alignment=ft.CrossAxisAlignment.START, expand=True, spacing=3),
                ], alignment=ft.MainAxisAlignment.START, vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=12),
                bgcolor=ft.Colors.WHITE, border_radius=8, border=ft.border.all(1, ft.Colors.GREY_300), padding=ft.padding.all(10),
            )
            
            item = ft.GestureDetector(
                content=item_container,
                on_double_tap=lambda e, a_id=assoc.get('id'): self.ir_para_associado(a_id)
            )
            lista_associados.append(item)
            
        if not lista_associados:
            lista_associados = [ft.Container(content=ft.Text("Nenhum associado cadastrado", color=ft.Colors.GREY_600, italic=True), alignment=ft.alignment.center, padding=20)]
            
        aba_associados = ft.Tab(
            text="Associados",
            content=ft.Container(
                content=ft.Column([
                    ft.ListView(lista_associados, expand=True, spacing=5, padding=5),
                    ft.Row([
                        ft.ElevatedButton(
                            "Novo associado", 
                            disabled=str(self.id_matricula) == '0', 
                            on_click=self.novo_associado,
                            style=ft.ButtonStyle(padding=ft.padding.symmetric(horizontal=16, vertical=10))
                        )
                    ], alignment=ft.MainAxisAlignment.END)
                ], expand=True),
                padding=10,
                expand=True
            )
        )
        
        # ABA ACONTECIMENTOS
        self.acontecimentos_dados = self.dados.get("acontecimentos", [])
        
        # Obter combinações únicas de uprod e escopo
        combinacoes = set()
        for a in self.acontecimentos_dados:
            uprod = a.get("uprod") or ""
            escopo = a.get("escopo") or ""
            if escopo.strip(): # Ignora escopos vazios na lista do filtro
                combinacoes.add(f"{uprod} - {escopo}")
                
        opcoes_filtro = [ft.dropdown.Option("Todos")]
        for combo in sorted(list(combinacoes)):
            opcoes_filtro.append(ft.dropdown.Option(combo))
            
        self.dropdown_filtro_ac = ft.Dropdown(
            options=opcoes_filtro, 
            value="Todos", 
            width=280, 
            content_padding=10,
            on_change=self.filtrar_acontecimentos,
            text_style=ft.TextStyle(size=14)
        )
        
        btn_novo_ac = ft.ElevatedButton(
            "Novo acontecimento", 
            disabled=str(self.id_matricula) == '0',
            on_click=lambda e: self.abrir_dialog_acontecimento(0),
            style=ft.ButtonStyle(padding=ft.padding.symmetric(horizontal=16, vertical=10))
        )
        
        header_ac = ft.Row(
            [
                ft.Text("Filtrar:", weight="bold", size=13, color=ft.Colors.GREY_700),
                self.dropdown_filtro_ac
            ], 
            vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=8
        )
        
        # Larguras fixas das colunas para manter cabeçalho e corpo alinhados
        self._ac_larguras = [90, 160, 70, 180]
        self._ac_titulos = ["Data", "Und. produção", "Escopo", "Acontecimento"]
        
        # Cabeçalho fixo (Row manual fora da área de scroll)
        cabecalho_ac_row = ft.Container(
            content=ft.Row(
                [ft.Container(
                    content=ft.Text(t, weight="bold", size=13),
                    width=w, padding=ft.padding.symmetric(horizontal=8, vertical=10)
                ) for t, w in zip(self._ac_titulos, self._ac_larguras)],
                spacing=0,
            ),
            bgcolor=ft.Colors.GREY_300,
            border_radius=ft.border_radius.only(top_left=4, top_right=4),
        )
        
        # Corpo com scroll (ListView de Rows com mesmas larguras)
        self.lista_acontecimentos = ft.ListView(expand=True, spacing=0, padding=0)
        self.filtrar_acontecimentos(None) # Inicializa as linhas
        
        tab_ac_container = ft.Container(
            content=ft.Column([
                cabecalho_ac_row,
                self.lista_acontecimentos,
            ], spacing=0, expand=True), 
            expand=True
        )
        
        aba_acontecimentos = ft.Tab(
            text="Acontecimentos",
            content=ft.Container(
                content=ft.Column([
                    header_ac, 
                    tab_ac_container,
                    ft.Row([btn_novo_ac], alignment=ft.MainAxisAlignment.END)
                ], spacing=10, expand=True),
                padding=10,
                expand=True
            )
        )
        
        self.conteudo = ft.Container(
            content=ft.Tabs(
                selected_index=0,
                animation_duration=300,
                tabs=[aba_associados, aba_acontecimentos],
                expand=1
            ),
            width=560, height=570, bgcolor=ft.Colors.GREY_200, border_radius=10, padding=10
        )
        
    def filtrar_acontecimentos(self, e):
        filtro = self.dropdown_filtro_ac.value
        self.lista_acontecimentos.controls.clear()
        idx = 0
        
        for a in self.acontecimentos_dados:
            uprod = a.get("uprod") or ""
            escopo = a.get("escopo") or ""
            
            mostrar = False
            if filtro == "Todos":
                mostrar = True
            elif not escopo.strip(): # Mostra sempre se escopo estiver vazio ou nulo
                mostrar = True
            elif f"{uprod} - {escopo}" == filtro:
                mostrar = True
                
            if mostrar:
                try:
                    dt_str = datetime.strptime(a.get("data", ""), "%Y-%m-%d").strftime("%d/%m/%Y")
                except:
                    dt_str = a.get("data", "")
                
                valores = [dt_str, uprod, escopo, a.get("tipo", "")]
                cor_fundo = ft.Colors.WHITE if idx % 2 == 0 else ft.Colors.GREY_100
                
                linha = ft.GestureDetector(
                    content=ft.Container(
                        content=ft.Row(
                            [ft.Container(
                                content=ft.Text(v, size=13, overflow=ft.TextOverflow.ELLIPSIS),
                                width=w, padding=ft.padding.symmetric(horizontal=8, vertical=10)
                            ) for v, w in zip(valores, self._ac_larguras)],
                            spacing=0,
                        ),
                        bgcolor=cor_fundo,
                    ),
                    on_double_tap_down=lambda e, id_ac=a.get('id'): self.abrir_dialog_acontecimento(id_ac)
                )
                self.lista_acontecimentos.controls.append(linha)
                idx += 1
                
        if e: # Atualiza a UI caso seja engatilhado por evento on_change
            self.lista_acontecimentos.update()

    def atualizar_acontecimentos(self, novos_acontecimentos):
        """Atualiza os dados de acontecimentos e reconstrói a lista e o filtro."""
        self.acontecimentos_dados = novos_acontecimentos
        self.dados["acontecimentos"] = novos_acontecimentos

        # Recalcular combinações únicas para o filtro
        combinacoes = set()
        for a in self.acontecimentos_dados:
            uprod = a.get("uprod") or ""
            escopo = a.get("escopo") or ""
            if escopo.strip():
                combinacoes.add(f"{uprod} - {escopo}")

        opcoes_filtro = [ft.dropdown.Option("Todos")]
        for combo in sorted(list(combinacoes)):
            opcoes_filtro.append(ft.dropdown.Option(combo))

        self.dropdown_filtro_ac.options = opcoes_filtro
        # Manter filtro atual se ainda existir, senão voltar a "Todos"
        valores_validos = {"Todos"} | combinacoes
        if self.dropdown_filtro_ac.value not in valores_validos:
            self.dropdown_filtro_ac.value = "Todos"

        self.filtrar_acontecimentos(None)
        self.dropdown_filtro_ac.update()
        self.lista_acontecimentos.update()

    def novo_associado(self, e):
        janelaNovoAssociado(self.page, self.id_matricula)
        
    def ir_para_associado(self, associado_id):
        self.page.voltar_dados['endereco'].append(self.page.route)
        self.page.voltar_dados['dados_pagina'].append({'id': self.id_matricula})
        self.page.session.set('tipo', 'associado')
        self.page.session.set('id', str(associado_id))
        self.page.go('/formulario')

    def abrir_dialog_acontecimento(self, id_acontecimento):
        janelaAcontecimento(self.page, self.id_matricula, id_acontecimento, ao_salvar=self.ao_salvar_acontecimento)


class MatriculaBase:
    def __init__(self, page):
        self.page = page
        self.page.title = "SPG ABIO: Matrícula"
        self.page.scroll = "auto"
        self.id = self.page.session.get('id')
        
        self.conteudo_principal = ft.Container(
            content=ft.ProgressRing(),
            alignment=ft.alignment.center,
            width=1140,
            height=570,
        )
        
        cabecalho = ft.Row([
            ft.PopupMenuButton(
                icon=ft.Icons.MENU,
                items=[
                    ft.PopupMenuItem(
                        text="Gerar mensalidades iniciais",
                        on_click=self.gerar_mensalidades_iniciais,
                    )
                ],
            ),
            ft.Text("SPG ABIO", size=24, weight="bold")
        ], alignment=ft.MainAxisAlignment.START, spacing=20)
        
        self.layout = ft.Column([
            cabecalho,
            self.conteudo_principal
        ], alignment=ft.MainAxisAlignment.START, horizontal_alignment=ft.CrossAxisAlignment.START, spacing=10)
        
        self.page.add(
            ft.Row(
                [self.layout],
                alignment=ft.MainAxisAlignment.CENTER,
            )
        )
        self.page.run_task(self.carregar_dados)
        
    async def carregar_dados(self):
        data_atual = datetime.now().strftime('%Y-%m-%d')
        
        def fetch():
            return self.page.cliente.rpc('preencher_f_matricula', {'p_data': data_atual, 'p_matricula_id': int(self.id)}).execute().data
            
        try:
            self.dados_completos = await asyncio.to_thread(fetch)
        except Exception as e:
            self.conteudo_principal.content = ft.Text(f"Erro ao carregar dados: {e}")
            self.conteudo_principal.update()
            return
            
        self.montar_layout_completo()
        
    def recarregar(self):
        self.page.run_task(self.carregar_dados)

    def montar_layout_completo(self):
        self.coluna_esq = ColunaEsquerda(self.page, self.dados_completos, self.salvar, self.voltar)
        self.coluna_dir = ColunaDireita(self.page, self.dados_completos, self.id, ao_salvar_acontecimento=self.ao_acontecimento_salvo)
        
        self.conteudo_principal.content = ft.Row(
            [self.coluna_esq.conteudo, self.coluna_dir.conteudo],
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.START,
            spacing=20
        )
        self.conteudo_principal.alignment = ft.alignment.top_left
        self.conteudo_principal.update()
        # Só agora os controles estão na página: podemos iniciar o lazy load dos dropdowns
        self.coluna_esq.iniciar_lazy_load()

    def ao_acontecimento_salvo(self, novos_acontecimentos=None, id_eliminado=None):
        """Callback chamado após salvar ou eliminar acontecimento com sucesso via RPC.
        Atualiza dados_completos e a aba de acontecimentos sem recarregar a página."""
        if id_eliminado is not None:
            novos_acontecimentos = [
                a for a in self.dados_completos.get("acontecimentos", [])
                if str(a.get("id")) != str(id_eliminado)
            ]

        if novos_acontecimentos is not None:
            self.dados_completos["acontecimentos"] = novos_acontecimentos
            self.coluna_dir.atualizar_acontecimentos(novos_acontecimentos)
        else:
            self.recarregar()
        
    def salvar(self, e):
        """Guarda apenas os dados_fixos da matrícula via RPC."""
        dados_fixos = self.dados_completos.get('dados_fixos', {})

        try:
            resposta = self.page.cliente.rpc(
                'salvar_f_matricula',
                {'p_json': dados_fixos}
            ).execute()
        except Exception as ex:
            aviso(self.page, f"Erro de ligação ao servidor: {ex}")
            return

        resultado = resposta.data if resposta and resposta.data else None
        if isinstance(resultado, str):
            try:
                resultado = json.loads(resultado)
            except ValueError:
                resultado = None

        novo_id = resultado.get('id') if isinstance(resultado, dict) else None

        if novo_id:
            # Atualizar id na estrutura de dados e na sessão
            self.id = novo_id
            self.dados_completos['dados_fixos']['id'] = novo_id
            self.page.session.set('id', novo_id)
            # Atualizar ultimo_valor no subdicionário financeiro e na UI
            if 'ultimo_valor' in resultado:
                self.coluna_esq.atualizar_ultimo_valor(resultado.get('ultimo_valor'))
            # Repor a cor normal em todos os campos
            self.coluna_esq.marcar_campos_salvos()
        else:
            aviso(self.page, "Erro ao salvar: sem resposta do servidor.")
        
    def gerar_mensalidades_iniciais(self, e):
        """Gera as mensalidades iniciais da matrícula via RPC e atualiza status_ultimos."""
        dados_completos = getattr(self, 'dados_completos', None)
        id_matricula = (
            (dados_completos or {}).get('dados_fixos', {}).get('id')
            or self.id
            or self.page.session.get('id')
        )
        try:
            matricula_id_val = int(id_matricula)
        except (ValueError, TypeError):
            aviso(self.page, "ID da matrícula inválido.")
            return

        if matricula_id_val <= 0:
            aviso(self.page, "Salve a matrícula antes de gerar as mensalidades iniciais.")
            return

        try:
            resposta = self.page.cliente.rpc(
                'gerar_mensalidades_iniciais',
                {'p_matricula_id': matricula_id_val}
            ).execute()
        except Exception as ex:
            aviso(self.page, f"Erro ao gerar mensalidades iniciais: {ex}")
            return

        resultado = resposta.data if resposta else None
        if isinstance(resultado, str):
            try:
                resultado = json.loads(resultado)
            except ValueError:
                resultado = None

        if not isinstance(resultado, dict):
            aviso(self.page, "Erro ao gerar mensalidades iniciais: resposta inválida do servidor.")
            return

        if not resultado.get('ok'):
            mensagem_erro = (
                resultado.get('mensagem')
                or resultado.get('erro')
                or resultado.get('message')
                or "Não foi possível gerar as mensalidades iniciais."
            )
            aviso(self.page, mensagem_erro)
            return

        status_ultimos = resultado.get('status_ultimos')
        if status_ultimos is not None and isinstance(dados_completos, dict):
            if not isinstance(dados_completos.get('financeiro'), dict):
                dados_completos['financeiro'] = {}
            dados_completos['financeiro']['status_ultimos'] = status_ultimos
            if hasattr(self, 'coluna_esq') and self.coluna_esq:
                self.coluna_esq.atualizar_status_ultimos(status_ultimos)

    def voltar(self, e):
        endereco_lista = self.page.voltar_dados.get('endereco', [])
        dados_lista    = self.page.voltar_dados.get('dados_pagina', [])
        retorno     = endereco_lista[-1] if endereco_lista else '/dashboard'
        voltar_dados = dados_lista[-1] if dados_lista else None
        
        if voltar_dados:
            for chave, valor in voltar_dados.items():
                self.page.session.set(chave, valor)
                
        if endereco_lista:
            self.page.voltar_dados['endereco'].pop()
        if dados_lista:
            self.page.voltar_dados['dados_pagina'].pop()
            
        self.page.go(retorno)


class janelaPagamento:
    def __init__(self, page, id_matricula, ao_salvar=None):
        self.page = page
        self.id_matricula = id_matricula
        self.ao_salvar = ao_salvar
        self.total_com_desconto_atual = 0.0

        hoje = datetime.now()
        self.data_consultada = hoje.strftime('%Y-%m-%d')
        self.dados_mensalidades = self.obter_dados(self.data_consultada)

        self.exibir_janela()

    def obter_dados(self, data_consulta=None):
        if not data_consulta:
            data_consulta = datetime.now().strftime('%Y-%m-%d')
        try:
            matricula_id_val = int(self.id_matricula) if self.id_matricula else 0
        except (ValueError, TypeError):
            matricula_id_val = 0

        try:
            resposta = self.page.cliente.rpc(
                'mensalidades_pendentes_json',
                {'p_data': data_consulta, 'p_matricula_id': matricula_id_val}
            ).execute()
            dados = resposta.data
            if isinstance(dados, str):
                import json
                dados = json.loads(dados)

            if dados and isinstance(dados, list):
                dados.sort(key=lambda x: str(x.get('vencimento') or x.get('competencia') or ''))

            return dados or []
        except Exception as err:
            print(f"Erro ao obter mensalidades pendentes: {err}")
            return []

    def recalcular_totais(self, e=None, atualizar_janela=True):
        if not self.dados_mensalidades:
            return

        subtotal = 0.0
        for item, chk in self.lista_controles:
            if chk.value:
                val = item.get('valor_atualizado', item.get('valor', 0.0))
                try:
                    subtotal += float(val)
                except (ValueError, TypeError):
                    pass

        desc_str = self.input_desconto.value or "0"
        desc_str = desc_str.replace('.', '').replace(',', '.') if ',' in desc_str else desc_str
        try:
            desconto = float(desc_str)
        except ValueError:
            desconto = 0.0

        desconto = max(0.0, desconto)
        total_com_desconto = max(0.0, subtotal - desconto)
        self.total_com_desconto_atual = total_com_desconto

        self.txt_total.value = f"R$ {subtotal:.2f}".replace('.', ',')
        self.txt_total_desconto.value = f"R$ {total_com_desconto:.2f}".replace('.', ',')

        if hasattr(self, 'btn_pagar') and self.btn_pagar:
            tem_selecionado = any(chk.value for _, chk in self.lista_controles)
            self.btn_pagar.disabled = not tem_selecionado

        if atualizar_janela and hasattr(self, 'janela') and self.janela:
            self.janela.update()

    def salvar_pagamento(self, e):
        vencimentos = []
        for item, chk in self.lista_controles:
            if chk.value:
                venc = item.get('vencimento') or item.get('competencia')
                if venc:
                    vencimentos.append(str(venc))

        if not vencimentos:
            aviso(self.page, "Selecione pelo menos uma mensalidade para pagar.")
            return

        data_pagamento = self.data_consultada if hasattr(self, 'data_consultada') and self.data_consultada else datetime.now().strftime('%Y-%m-%d')
        try:
            matricula_id_val = int(self.id_matricula) if self.id_matricula else 0
        except (ValueError, TypeError):
            matricula_id_val = 0

        valor_pago = round(float(self.total_com_desconto_atual), 2)

        try:
            resposta = self.page.cliente.rpc(
                'salvar_pagamento_mensalidades',
                {
                    'p_matricula_id': matricula_id_val,
                    'p_data': data_pagamento,
                    'p_vencimentos': vencimentos,
                    'p_valor_pago': valor_pago
                }
            ).execute()

            novo_financeiro = resposta.data
            if isinstance(novo_financeiro, str):
                import json
                novo_financeiro = json.loads(novo_financeiro)

            self.limpar_overlay()
            self.janela.open = False
            self.page.update()

            if self.ao_salvar and callable(self.ao_salvar):
                self.ao_salvar(novo_financeiro)

        except Exception as err:
            aviso(self.page, f"Erro ao salvar pagamento: {err}")

    @staticmethod
    def _formatar_data(data_str):
        if not data_str:
            return ""
        try:
            dt = datetime.strptime(str(data_str), '%Y-%m-%d')
            return dt.strftime('%d/%m/%Y')
        except (ValueError, TypeError):
            return str(data_str)

    def limpar_overlay(self, e=None):
        if hasattr(self, 'date_picker') and self.date_picker in self.page.overlay:
            self.page.overlay.remove(self.date_picker)

    def fechar_janela(self, e=None):
        self.limpar_overlay()
        self.janela.open = False
        self.page.update()

    def abrir_date_picker(self):
        try:
            val = (self.input_data.value or "").strip()
            dt = datetime.strptime(val, '%d/%m/%Y')
            self.date_picker.value = dt
        except Exception:
            self.date_picker.value = datetime.now()
        self.date_picker.open = True
        self.page.update()

    def ao_selecionar_data_picker(self, e):
        val = self.date_picker.value
        if val:
            if isinstance(val, str):
                try:
                    dt = datetime.fromisoformat(val)
                    nova_data = dt.strftime('%d/%m/%Y')
                except Exception:
                    nova_data = val
            elif hasattr(val, 'strftime'):
                nova_data = val.strftime('%d/%m/%Y')
            else:
                nova_data = str(val)

            self.input_data.value = nova_data
            self.input_data.update()
            self.processar_nova_data(nova_data)

    def ao_digitar_data(self, e):
        self.mascara_data.on_change(e)
        val = (e.control.value or "").strip()
        if len(val) == 10:
            self.processar_nova_data(val)

    def ao_confirmar_data(self, e):
        val = (self.input_data.value or "").strip()
        if len(val) == 10:
            self.processar_nova_data(val)
        else:
            if hasattr(self, 'data_consultada') and self.data_consultada:
                try:
                    self.input_data.value = datetime.strptime(self.data_consultada, '%Y-%m-%d').strftime('%d/%m/%Y')
                    self.input_data.update()
                except Exception:
                    pass

    def processar_nova_data(self, data_str):
        if not data_str:
            return
        try:
            dt = datetime.strptime(data_str, '%d/%m/%Y')
            data_sql = dt.strftime('%Y-%m-%d')
        except ValueError:
            return

        if data_sql == getattr(self, 'data_consultada', None):
            return

        self.data_consultada = data_sql
        self.dados_mensalidades = self.obter_dados(data_sql)
        self.atualizar_tabela_e_totais(atualizar_janela=True)

    def atualizar_tabela_e_totais(self, atualizar_janela=True):
        if not self.dados_mensalidades:
            self.lista_controles = []
            self.container_tabela.content = ft.Container(
                content=ft.Text(
                    "Não existem mensalidades em aberto",
                    size=14,
                    color=ft.Colors.GREY_700,
                    weight="bold",
                    text_align=ft.TextAlign.CENTER,
                ),
                alignment=ft.alignment.center,
                height=250,
            )
            self.txt_total.value = "R$ 0,00"
            self.txt_total.color = ft.Colors.GREY_500
            self.input_desconto.value = "0,00"
            self.input_desconto.disabled = True
            self.txt_total_desconto.value = "R$ 0,00"
            self.txt_total_desconto.color = ft.Colors.GREY_500
            self.total_com_desconto_atual = 0.0
            if hasattr(self, 'btn_pagar') and self.btn_pagar:
                self.btn_pagar.disabled = True
        else:
            self.input_desconto.disabled = False
            self.txt_total.color = None
            self.txt_total_desconto.color = ft.Colors.GREEN_700

            itens = self.dados_mensalidades[:5]
            self.lista_controles = []
            rows_tabela = []

            for item in itens:
                venc_raw = item.get('vencimento', '')
                venc_fmt = self._formatar_data(venc_raw)
                val_num = item.get('valor_atualizado', item.get('valor', 0.0))
                try:
                    val_float = float(val_num)
                except (ValueError, TypeError):
                    val_float = 0.0
                val_fmt = f"R$ {val_float:.2f}".replace('.', ',')

                chk = ft.Checkbox(value=True, on_change=self.recalcular_totais)
                self.lista_controles.append((item, chk))

                rows_tabela.append(
                    ft.DataRow(cells=[
                        ft.DataCell(ft.Text(venc_fmt)),
                        ft.DataCell(ft.Text(val_fmt)),
                        ft.DataCell(chk),
                    ])
                )

            self.tabela.rows = rows_tabela
            self.container_tabela.content = ft.Column([self.tabela], scroll=ft.ScrollMode.AUTO)
            self.recalcular_totais(atualizar_janela=False)

        if atualizar_janela and hasattr(self, 'janela') and self.janela:
            self.janela.update()

    def montar_janela(self):
        self.mascara_data = aplicarMascara('data')
        hoje = datetime.now()
        data_hoje_fmt = hoje.strftime('%d/%m/%Y')

        if not getattr(self.page, 'locale_configuration', None):
            self.page.locale_configuration = ft.LocaleConfiguration(
                supported_locales=[ft.Locale("pt", "BR"), ft.Locale("pt")],
                current_locale=ft.Locale("pt", "BR")
            )

        self.date_picker = ft.DatePicker(
            value=hoje,
            cancel_text="Cancelar",
            confirm_text="Confirmar",
            help_text="Selecione a data",
            field_label_text="Digitar data",
            error_format_text="Data inválida",
            error_invalid_text="Data fora do intervalo",
            on_change=self.ao_selecionar_data_picker
        )
        self.page.overlay.append(self.date_picker)

        self.input_data = ft.TextField(
            value=data_hoje_fmt,
            width=165,
            height=38,
            text_align=ft.TextAlign.CENTER,
            content_padding=ft.padding.all(6),
            keyboard_type=ft.KeyboardType.DATETIME,
            suffix=ft.IconButton(
                icon=ft.Icons.CALENDAR_MONTH,
                icon_size=18,
                tooltip="Selecionar data",
                on_click=lambda _: self.abrir_date_picker()
            ),
            on_change=self.ao_digitar_data,
            on_blur=self.ao_confirmar_data,
            on_submit=self.ao_confirmar_data
        )

        self.lista_controles = []
        self.tabela = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("Vencimento", weight="bold")),
                ft.DataColumn(ft.Text("Valor", weight="bold")),
                ft.DataColumn(ft.Text("Pagar", weight="bold")),
            ],
            rows=[],
            heading_row_color=ft.Colors.GREY_300,
            data_row_min_height=38,
            data_row_max_height=42,
            column_spacing=35,
        )

        self.container_tabela = ft.Container(
            height=250,
            alignment=ft.alignment.center
        )

        self.txt_total = ft.Text("R$ 0,00", weight="bold", size=14)
        self.input_desconto = ft.TextField(
            value="0,00",
            width=110,
            height=38,
            text_align=ft.TextAlign.RIGHT,
            content_padding=ft.padding.all(6),
            keyboard_type=ft.KeyboardType.NUMBER,
            on_change=self.recalcular_totais
        )
        self.txt_total_desconto = ft.Text("R$ 0,00", weight="bold", size=15, color=ft.Colors.GREEN_700)
        self.btn_pagar = ft.ElevatedButton("Pagar", on_click=self.salvar_pagamento)

        # Montar estado inicial da tabela e totais
        self.atualizar_tabela_e_totais(atualizar_janela=False)

        conteudo_dialogo = ft.Container(
            width=480, height=440,
            content=ft.Column([
                ft.Row([
                    ft.Text("Data:", weight="bold", size=14),
                    self.input_data
                ], alignment=ft.MainAxisAlignment.START, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                self.container_tabela,
                ft.Divider(height=10),
                ft.Row([
                    ft.Text("Total:", weight="bold", size=14),
                    self.txt_total
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Row([
                    ft.Text("Desconto (R$):", size=14),
                    self.input_desconto
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Row([
                    ft.Text("Total com desconto:", weight="bold", size=15),
                    self.txt_total_desconto
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ], spacing=10, scroll=ft.ScrollMode.AUTO)
        )

        return ft.AlertDialog(
            title=ft.Text("Pagamento de Mensalidades"),
            content=conteudo_dialogo,
            actions=[
                self.btn_pagar,
                ft.ElevatedButton("Cancelar", on_click=self.fechar_janela)
            ],
            on_dismiss=self.limpar_overlay
        )

    def fechar_janela(self, e=None):
        self.limpar_overlay()
        self.janela.open = False
        self.page.update()

    def exibir_janela(self):
        self.janela = self.montar_janela()
        self.page.overlay.append(self.janela)
        self.janela.open = True
        self.page.update()


class janelaNovoAssociado:
    def __init__(self, page, matricula_id):
        self.page = page
        self.matricula_id = matricula_id
        self.exibir_janela()
        
    def exibir_janela(self):
        self.montar_janela()
        self.page.overlay.append(self.janela)
        self.janela.open = True
        self.page.update()

    def montar_janela(self):
        self.nome = ft.TextField(label="Nome")
        self.cpf = ft.TextField(
            label="CPF",
            on_change=MASCARA_CPF_CNPJ.on_change
        )
        self.mensagem = ft.Text("", color="red", size=12)

        self.janela = ft.AlertDialog(
            title=ft.Text("Novo associado"),
            content=ft.Container(
                width=350, height=140,
                content=ft.Column([self.nome, self.cpf, self.mensagem])
            ),
            actions=[
                ft.ElevatedButton("Ir", on_click=lambda e: self.ir()),
                ft.ElevatedButton("Cancelar", on_click=lambda e: self.cancelar())
            ]
        )

    def ir(self):
        cpf = MASCARA_CPF_CNPJ.salvar_limpo(self.cpf.value)
        if len(cpf) not in (11, 14):
            self.mensagem.value = "CPF/CNPJ inválido"
            self.janela.update()
            return
            
        self.mensagem.value = ""
        self.janela.update()

        try:
            resposta = self.page.cliente.rpc('vincular_associado', {
                'p_nome': self.nome.value,
                'p_cpf': cpf,
                'p_matricula': int(self.matricula_id)
            }).execute()
        except Exception as e:
            self.mensagem.value = f"Erro: {e}"
            self.janela.update()
            return

        self.janela.open = False
        self.page.update()

        self.page.voltar_dados['endereco'].append(self.page.route)
        self.page.voltar_dados['dados_pagina'].append({'id': self.matricula_id})

        self.page.session.set("tipo", "associado")
        self.page.session.set('id', resposta.data)
        self.page.go('/formulario')

    def cancelar(self):
        self.janela.open = False
        self.page.update()


class janelaAcontecimento:
    def __init__(self, page, id_matricula, id_acontecimento=0, ao_salvar=None, escopo=False, ao_fechar=None):
        self.page = page
        self.id_matricula = id_matricula
        self.id_acontecimento = id_acontecimento
        self.ao_salvar = ao_salvar
        self.escopo = escopo
        self.ao_fechar = ao_fechar
        
        self.dados_acontecimento = self.obter_dados()
        if not self.dados_acontecimento:
            aviso(self.page, "Erro ao carregar dados do acontecimento")
            return
            
        self.controles_dinamicos = {}
        self.exibir_janela()

    def obter_dados(self):
        try:
            resposta = self.page.cliente.rpc(
                'obter_acontecimento',
                {
                    'p_id': int(self.id_matricula),
                    'p_escopo': self.escopo,
                    'p_acontecimento_id': int(self.id_acontecimento)
                }
            ).execute()
            dados = resposta.data
            if isinstance(dados, str):
                import json
                dados = json.loads(dados)
            return dados
        except Exception as err:
            print(f"Erro ao obter acontecimento: {err}")
            return None

    def montar_janela(self):
        dados_basicos = self.dados_acontecimento.get('dados', {})
        data_inicial = dados_basicos.get('data') or ''
        
        mascara_data = aplicarMascara('data')
        data_formatada = mascara_data.aplicar_mascara(data_inicial)
        
        if not getattr(self.page, 'locale_configuration', None):
            self.page.locale_configuration = ft.LocaleConfiguration(
                supported_locales=[ft.Locale("pt", "BR"), ft.Locale("pt")],
                current_locale=ft.Locale("pt", "BR")
            )
            
        self.date_picker = ft.DatePicker(
            cancel_text="Cancelar",
            confirm_text="Confirmar",
            help_text="Selecione a data",
            field_label_text="Digitar data",
            error_format_text="Data inválida",
            error_invalid_text="Data fora do intervalo",
            on_change=self.ao_selecionar_data_picker
        )
        self.page.overlay.append(self.date_picker)
        
        self.input_data = ft.TextField(
            label="Data", 
            value=data_formatada,
            width=165, 
            suffix=ft.IconButton(
                icon=ft.Icons.CALENDAR_MONTH,
                icon_size=18,
                tooltip="Selecionar data",
                on_click=lambda _: self.abrir_date_picker()
            ),
            on_change=mascara_data.on_change
        )
        
        lista_tipos = self.dados_acontecimento.get('tipos') or []
        print(lista_tipos)
        lista_tipos_ordenados = sorted(lista_tipos, key=lambda x: x.get('ordem', 0))
        
        opcoes_tipo = [
            ft.dropdown.Option(key=str(t['id']), text=t['nome'])
            for t in lista_tipos_ordenados
        ]
        
        tipo_inicial = str(dados_basicos.get('tipo') or '')
        self.dd_tipo = ft.Dropdown(
            options=opcoes_tipo,
            value=tipo_inicial if tipo_inicial else None,
            width=300,
            label="Tipo de acontecimento",
            on_change=self.tipo_alterado,
            disabled=(self.id_acontecimento != 0)
        )
        
        self.container_campos = ft.Column(spacing=10)
        self.txt_mensagem = ft.Text("", color=ft.Colors.RED_700, size=13)
        
        self.btn_eliminar = ft.ElevatedButton(
            "Eliminar", 
            color=ft.Colors.WHITE,
            bgcolor=ft.Colors.RED_700, 
            on_click=self.eliminar_acontecimento,
            visible=self.dados_acontecimento.get('permitido_eliminar', False)
        )
        
        self.btn_salvar = ft.ElevatedButton(
            "Salvar", 
            on_click=self.salvar_acontecimento
        )
        
        self.btn_cancelar = ft.ElevatedButton(
            "Cancelar", 
            on_click=self.fechar_janela
        )
        
        self.atualizar_campos_dinamicos()
        
        layout_conteudo = ft.Container(
            width=480,
            content=ft.Column([
                ft.Row([self.input_data, self.dd_tipo], spacing=10),
                ft.Divider(height=10),
                self.container_campos,
                self.txt_mensagem
            ], spacing=10, scroll=ft.ScrollMode.AUTO),
            padding=10
        )
        
        titulo_dialog = "Editar Acontecimento" if self.id_acontecimento != 0 else "Novo Acontecimento"
        
        self.janela = ft.AlertDialog(
            modal=True,
            title=ft.Text(titulo_dialog),
            content=layout_conteudo,
            actions=[
                self.btn_eliminar,
                self.btn_salvar,
                self.btn_cancelar
            ],
            actions_alignment=ft.MainAxisAlignment.END
        )
        return self.janela

    def tipo_alterado(self, e):
        self.atualizar_campos_dinamicos()

    def atualizar_campos_dinamicos(self):
        self.container_campos.controls.clear()
        self.controles_dinamicos.clear()
        
        tipo_selecionado = self.dd_tipo.value
        if not tipo_selecionado:
            if self.container_campos.page:
                self.container_campos.update()
            return
            
        detalhes_map = self.dados_acontecimento.get('detalhes') or {}
        campos_lista = detalhes_map.get(str(tipo_selecionado)) or []
        campos_lista_ordenados = sorted(campos_lista, key=lambda x: x.get('ordem', 999))
        
        tipos_lista = self.dados_acontecimento.get('tipos') or []
        tipo_info = next((t for t in tipos_lista if str(t['id']) == str(tipo_selecionado)), None)
        exige_verificacao = tipo_info.get('verificar', False) if tipo_info else False
        
        self.btn_salvar.text = "Verificar" if exige_verificacao else "Salvar"
        
        for field in campos_lista_ordenados:
            campo_name = field['campo']
            rotulo = field['rotulo']
            mascara = field.get('mascara')
            valor_inicial = field.get('valor')
            if valor_inicial is None:
                valor_inicial = ''
            else:
                valor_inicial = str(valor_inicial)
            
            if mascara:
                mask_inst = aplicarMascara(mascara)
                valor_inicial = mask_inst.aplicar_mascara(valor_inicial)
                on_change_cb = mask_inst.on_change
            else:
                mask_inst = None
                on_change_cb = None
                
            if campo_name == 'observacoes' and not mascara:
                tf = ft.TextField(
                    label=rotulo,
                    value=valor_inicial,
                    multiline=True,
                    min_lines=2,
                    max_lines=4,
                    width=460
                )
            else:
                tf = ft.TextField(
                    label=rotulo,
                    value=valor_inicial,
                    on_change=on_change_cb,
                    width=460
                )
            
            self.container_campos.controls.append(tf)
            self.controles_dinamicos[campo_name] = {
                'control': tf,
                'field_def': field,
                'mask_inst': mask_inst
            }
            
        if self.container_campos.page:
            self.container_campos.update()
            self.btn_salvar.update()

    def exibir_janela(self):
        self.janela = self.montar_janela()
        self.page.overlay.append(self.janela)
        self.janela.open = True
        self.page.update()

    def abrir_date_picker(self):
        try:
            val = (self.input_data.value or "").strip()
            dt = datetime.strptime(val, '%d/%m/%Y')
            self.date_picker.value = dt
        except Exception:
            self.date_picker.value = datetime.now()
        self.date_picker.open = True
        self.page.update()

    def ao_selecionar_data_picker(self, e):
        val = self.date_picker.value
        if val:
            if isinstance(val, str):
                try:
                    dt = datetime.fromisoformat(val)
                    nova_data = dt.strftime('%d/%m/%Y')
                except Exception:
                    nova_data = val
            elif hasattr(val, 'strftime'):
                nova_data = val.strftime('%d/%m/%Y')
            else:
                nova_data = str(val)

            self.input_data.value = nova_data
            self.input_data.update()

    def limpar_overlay(self):
        if hasattr(self, 'date_picker') and self.date_picker in self.page.overlay:
            self.page.overlay.remove(self.date_picker)

    def fechar_janela(self, e=None):
        self.limpar_overlay()
        if hasattr(self, 'janela') and self.janela:
            self.janela.open = False
        self.page.update()
        if self.ao_fechar and callable(self.ao_fechar):
            self.ao_fechar()

    def eliminar_acontecimento(self, e):
        try:
            resposta = self.page.cliente.rpc('eliminar_acontecimento', {'p_id': self.id_acontecimento}).execute()
            if resposta and resposta.data is False:
                self.txt_mensagem.value = "Não foi possível eliminar o acontecimento."
                self.txt_mensagem.update()
                return

            if self.ao_salvar and callable(self.ao_salvar):
                try:
                    self.ao_salvar(id_eliminado=self.id_acontecimento)
                except TypeError:
                    self.ao_salvar()
            self.fechar_janela()
        except Exception as ex:
            self.txt_mensagem.value = f"Erro ao eliminar: {ex}"
            self.txt_mensagem.update()

    def salvar_acontecimento(self, e):
        data_raw = self.input_data.value
        mask_data = aplicarMascara('data')
        data_limpa = mask_data.salvar_limpo(data_raw)
        
        try:
            dt = datetime.strptime(data_raw, '%d/%m/%Y')
            data_db = dt.strftime('%Y/%m/%d')
        except ValueError:
            self.txt_mensagem.value = "Por favor, insira uma data válida (DD/MM/AAAA)."
            self.txt_mensagem.update()
            return
            
        tipo_selecionado = self.dd_tipo.value
        if not tipo_selecionado:
            self.txt_mensagem.value = "Selecione um tipo de acontecimento."
            self.txt_mensagem.update()
            return
            
        # Atualizar valores na estrutura original (mesma que veio de obter_acontecimento)
        dados_basicos = self.dados_acontecimento.get('dados', {})
        dados_basicos['data'] = data_db
        dados_basicos['tipo'] = int(tipo_selecionado)

        # Atualizar valores dos detalhes na lista original
        detalhes_map = self.dados_acontecimento.get('detalhes') or {}
        campos_lista = detalhes_map.get(str(tipo_selecionado)) or []
        for field in campos_lista:
            campo_name = field['campo']
            if campo_name in self.controles_dinamicos:
                info = self.controles_dinamicos[campo_name]
                raw_val = info['control'].value or ""
                if info['mask_inst']:
                    field['valor'] = info['mask_inst'].salvar_limpo(raw_val)
                else:
                    field['valor'] = raw_val

        try:
            resposta = self.page.cliente.rpc(
                'salvar_acontecimento',
                {'p_json': self.dados_acontecimento}
            ).execute()

            resultado = resposta.data
            if isinstance(resultado, str):
                import json
                resultado = json.loads(resultado)

            if not resultado.get('ok'):
                self.txt_mensagem.value = resultado.get('erro', 'Erro desconhecido ao salvar.')
                self.txt_mensagem.update()
                return

            novos_dados = resultado.get('detalhes') or resultado.get('acontecimentos')
            if self.ao_salvar and callable(self.ao_salvar):
                self.ao_salvar(novos_dados)
            self.fechar_janela()
        except Exception as ex:
            self.txt_mensagem.value = f"Erro ao salvar: {ex}"
            self.txt_mensagem.update()


def iniciar_matricula(matricula = 7):
    def main(page: ft.Page):
        from escudo_supabase import login_supabase
        page.cliente = login_supabase()
        page.session.set("id", matricula)
        page.avancar_dados = {'endereco': [], 'dados_pagina': []}
        page.voltar_dados = {'endereco': [], 'dados_pagina': []}
        
        MatriculaBase(page)

    return main

if __name__ == "__main__":
    ft.app(target=iniciar_matricula(), view=ft.AppView.WEB_BROWSER)
