import os
import flet as ft
import flet.fastapi as flet_fastapi
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from dashboard import DashboardBase
from formulario_base import baseFormulario
from pag_matricula import MatriculaBase
from lista_produtos import baseProdutos
from escudo_supabase import criar_cliente_supabase
from pag_login import LoginBase
from pag_recuperar_senha import RecuperarSenhaBase
from grupo_dashboard import grupoBase
from pag_configuracoes import ConfiguracoesBase
from relatorio_financeiro import relatorioFinanceiroBase
from relatorio_financeiro_grupo import relatorioFinanceiroGrupoBase

_DIR_BASE = os.path.dirname(os.path.abspath(__file__))
_DIR_ASSETS = os.path.join(_DIR_BASE, "assets")
_DIR_CERTIFICADOS = os.path.join(_DIR_ASSETS, "certificados")

def main(page: ft.Page):
    # Inicializa cliente sem logar automaticamente (agora o login é na tela)
    page.cliente = criar_cliente_supabase()
    page.voltar_dados = {'endereco': [], 'dados_pagina': []}
    page.avancar_dados = {}
    page.auth_user = None  # Cache para o usuário autenticado
    page.salvar_sessao = False
    page._tokens_salvos = None

    def sincronizar_tokens_salvos(sessao):
        """Mantém os tokens persistidos no client_storage atualizados após renovações."""
        if not page.salvar_sessao or not sessao:
            return
        tokens_atuais = (sessao.access_token, sessao.refresh_token)
        if tokens_atuais != page._tokens_salvos:
            page.client_storage.set("sb_access_token", sessao.access_token)
            page.client_storage.set("sb_refresh_token", sessao.refresh_token)
            page._tokens_salvos = tokens_atuais
    page.locale_configuration = ft.LocaleConfiguration(
        supported_locales=[ft.Locale("pt", "BR"), ft.Locale("pt")],
        current_locale=ft.Locale("pt", "BR")
    )

    # Público: rotas que não precisam de login
    PUBLIC_ROUTES = ["/login", "/recuperar-senha", "/certificados/"]

    def route_change(route):
        import traceback

        # Rota raiz redireciona para o dashboard (auth check cuida do resto)
        if page.route == "/" or page.route == "":
            page.go("/dashboard")
            return
        
        if page.route == "/login" and page.auth_user is not None:
            page.go("/dashboard")
            return

        # Verificar se o usuário está logado para rotas protegidas
        rota_publica = any(page.route == r or page.route.startswith(r) for r in PUBLIC_ROUTES)
        if not rota_publica:
            if page.auth_user is None:
                try:
                    sessao = page.cliente.auth.get_session()
                    if sessao:
                        page.auth_user = sessao.user
                    else:
                        print(f"[AUTH] Usuário não logado. Redirecionando de {page.route} para /login")
                        page.go("/login")
                        return
                except Exception as e:
                    print(f"[AUTH] Erro ao verificar sessão: {e}")
                    page.go("/login")
                    return
            elif page.salvar_sessao:
                try:
                    sincronizar_tokens_salvos(page.cliente.auth.get_session())
                except Exception:
                    pass

        try:
            page.clean()
            for ctrl in list(page.overlay):
                if hasattr(ctrl, "open"):
                    ctrl.open = False
            page.overlay.clear()
            
            if page.route == "/login":
                LoginBase(page)
            elif page.route == "/dashboard": 
                DashboardBase(page)
            elif page.route == "/formulario":
                baseFormulario(page)
            elif page.route == "/matricula":
                MatriculaBase(page)
            elif page.route == "/produtos":
                baseProdutos(page)
            elif page.route == "/painel_grupo":
                grupoBase(page)
            elif page.route == "/relatorio_financeiro":
                relatorioFinanceiroBase(page)
            elif page.route == "/relatorio_financeiro_grupo":
                relatorioFinanceiroGrupoBase(page)
            elif page.route == "/recuperar-senha" or page.route.startswith("/recuperar-senha?"):
                RecuperarSenhaBase(page)
            elif page.route == "/configuracoes":
                ConfiguracoesBase(page)
            page.update()
        except Exception as e:
            error_trace = traceback.format_exc()
            page.clean()
            page.add(
                ft.Column([
                    ft.Icon(ft.Icons.ERROR_OUTLINE, color="red", size=60),
                    ft.Text("Ops! Algo deu errado.", size=25, weight=ft.FontWeight.BOLD),
                    ft.Container(
                        content=ft.Text(f"{str(e)}", color="white", weight=ft.FontWeight.BOLD),
                        bgcolor="red", padding=10, border_radius=5
                    ),
                    ft.Container(
                        content=ft.Column([
                            ft.Text("Detalhes técnicos:", weight=ft.FontWeight.BOLD),
                            ft.Text(error_trace, font_family="monospace", size=12, selectable=True)
                        ], scroll=ft.ScrollMode.ALWAYS),
                        height=300,
                        bgcolor=ft.Colors.GREY_200,
                        padding=10,
                        border_radius=5,
                    ),
                    ft.ElevatedButton("Voltar", on_click=lambda _: page.go("/dashboard"))
                ],
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                scroll=ft.ScrollMode.AUTO
                )
            )
            page.update()

    page.on_route_change = route_change

    # Tenta restaurar sessão salva no navegador (equivalente a cookies)
    def restaurar_sessao():
        try:
            access_token = page.client_storage.get("sb_access_token")
            refresh_token = page.client_storage.get("sb_refresh_token")
            if access_token and refresh_token:
                resposta = page.cliente.auth.set_session(access_token, refresh_token)
                sessao = getattr(resposta, "session", None) or page.cliente.auth.get_session()
                if sessao:
                    page.auth_user = sessao.user
                    page.salvar_sessao = True
                    page._tokens_salvos = (access_token, refresh_token)
                    sincronizar_tokens_salvos(sessao)
                    print("[AUTH] Sessão restaurada do client_storage")
                    return True
        except Exception as e:
            print(f"[AUTH] Falha ao restaurar sessão: {e}")
            page.salvar_sessao = False
            page._tokens_salvos = None
            try:
                page.client_storage.remove("sb_access_token")
                page.client_storage.remove("sb_refresh_token")
            except Exception:
                pass
        return False

    # Lógica de entrada inicial
    if page.route == "/" or page.route == "" or page.route is None:
        if restaurar_sessao():
            page.go("/dashboard")
        else:
            page.go("/login")
    else:
        # Se veio com uma rota específica na URL, tenta restaurar sessão antes
        sessao_restaurada = restaurar_sessao()
        if page.route == "/login" and sessao_restaurada:
            page.go("/dashboard")
        else:
            page.on_route_change(page.route)


# ---------------------------------------------------------------------------
# Servidor FastAPI — substitui ft.app() interno
# As rotas aqui registadas TÊM PRIORIDADE sobre o SPA do Flet,
# porque são resolvidas antes do mount em "/".
# ---------------------------------------------------------------------------
fastapi_app = FastAPI()

@fastapi_app.get("/certificados/{filename}")
async def serve_ficheiro(filename: str):
    """Serve PDFs e CSVs gerados pela app, contornando o SPA do Flet."""
    caminho = os.path.join(_DIR_CERTIFICADOS, filename)
    if not os.path.isfile(caminho):
        return JSONResponse({"erro": "Ficheiro não encontrado"}, status_code=404)

    if filename.endswith(".pdf"):
        media_type = "application/pdf"
    elif filename.endswith(".csv"):
        media_type = "text/csv; charset=utf-8"
    else:
        media_type = "application/octet-stream"

    # Sem filename= → Content-Disposition: inline → browser exibe o PDF na aba
    return FileResponse(caminho, media_type=media_type)


# Flet montado em "/" DEPOIS das rotas personalizadas
fastapi_app.mount("/", flet_fastapi.app(main, assets_dir=_DIR_ASSETS))


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(fastapi_app, host="0.0.0.0", port=port)