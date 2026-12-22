import time
import httpx
import flet as ft
from supabase import create_client, ClientOptions
from dotenv import load_dotenv
import os

# escudo_supabase (decorador) removido — tratamento de erros centralizado em main.py

_METODOS_IDEMPOTENTES = {"GET", "HEAD", "OPTIONS", "PUT", "DELETE"}
_ERROS_CONEXAO_TRANSITORIOS = (httpx.RemoteProtocolError, httpx.ReadError)


class _RetryTransport(httpx.BaseTransport):
    """Transport HTTP/1.1 com descarte rápido de conexões ociosas e retry seguro."""

    def __init__(self, max_retries: int = 2, keepalive_expiry: float = 20.0):
        self._max_retries = max_retries
        self._transport = httpx.HTTPTransport(
            http2=False,
            retries=max_retries,  # já cobre ConnectError/ConnectTimeout em qualquer método
            limits=httpx.Limits(keepalive_expiry=keepalive_expiry),
        )

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        pode_repetir = request.method.upper() in _METODOS_IDEMPOTENTES
        tentativas = self._max_retries + 1 if pode_repetir else 1

        for tentativa in range(tentativas):
            try:
                return self._transport.handle_request(request)
            except _ERROS_CONEXAO_TRANSITORIOS:
                if tentativa >= tentativas - 1:
                    raise
                time.sleep(0.2 * (tentativa + 1))

    def close(self) -> None:
        self._transport.close()


def criar_cliente_supabase():
    load_dotenv()
    endereco = os.getenv("ENDERECO")
    chave = os.getenv("CHAVE")
    http_client = httpx.Client(
        transport=_RetryTransport(max_retries=2, keepalive_expiry=20.0),
        timeout=30.0,
    )
    return create_client(endereco, chave, options=ClientOptions(httpx_client=http_client))

def login_supabase(cliente=None):
    # Mantendo compatibilidade com código antigo se chamado sem argumentos (embora o ideal seja migrar)
    if cliente is None:
         cliente = criar_cliente_supabase()

    load_dotenv()
    usuario = os.getenv("USUARIO")
    senha = os.getenv("SENHA")
    
    try:
        cliente.auth.sign_in_with_password({ "email": usuario, "password": senha })
        return cliente
    except Exception as e:
        print(f"Erro no login automático: {e}")
        return cliente

class aviso():
    def __init__(self, page, aviso = 'Algum erro aconteceu'):
        self.page = page
        self.aviso = ft.Text(aviso)
        self.mostrar_aviso()

    def montar_aviso(self):
        return ft.AlertDialog(
            title=ft.Text("Atenção!"),
            content=ft.Container(
                width=300, height=100,
                content=ft.Column([self.aviso])
            ),
            actions=[
                ft.TextButton("Fechar", on_click=self.fechar_janela)
            ]
        )

    def mostrar_aviso(self):
        self.janela_aviso = self.montar_aviso()
        self.page.overlay.append(self.janela_aviso)
        self.janela_aviso.open = True
        self.page.update()

    def fechar_janela(self, e):
        self.janela_aviso.open = False
        self.page.update()