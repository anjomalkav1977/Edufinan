import os
import json
import csv
import time
import threading
import subprocess
import webbrowser
import urllib.request
import urllib.error
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler

# =====================================================================
# PASSO 1: CONFIGURACAO DE CAMINHOS E VARIAVEIS
# =====================================================================
print("[PASSO 1/4] Configurando diretorios e parametros iniciais...", flush=True)

PORTA_INICIAL = 8000
PASTA_ATUAL = Path(__file__).resolve().parent
DIRETORIO_DADOS = PASTA_ATUAL / "data" if (PASTA_ATUAL / "data").exists() else PASTA_ATUAL.parent / "data"
API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
MODELO_GEMINI = "gemini-3.5-flash-lite"

print(f"   -> Pasta do script: {PASTA_ATUAL}", flush=True)
print(f"   -> Pasta de dados:  {DIRETORIO_DADOS}", flush=True)
print(f"   -> Modelo ativo:    {MODELO_GEMINI}", flush=True)

historico_chat = [
    {
        "role": "model",
        "parts": [{"text": "Ola! Ja analisei seu perfil e seu historico financeiro. Como posso ajudar voce a organizar suas financas ou entender melhor seus investimentos hoje?"}]
    }
]

# =====================================================================
# PASSO 2: LEITURA DA BASE DE CONHECIMENTO (CSV E JSON)
# =====================================================================
def carregar_base_conhecimento(diretorio: Path) -> str:
    print("[PASSO 2/4] Lendo arquivos da base de conhecimento...", flush=True)
    if not diretorio.exists():
        print(f"   [AVISO] Pasta '{diretorio}' nao encontrada!", flush=True)
        return f"AVISO: Pasta '{diretorio}' nao encontrada. Crie a pasta 'data' com os arquivos CSV/JSON."

    contexto_partes = []

    for arquivo in sorted(diretorio.iterdir()):
        if arquivo.suffix == ".csv":
            try:
                with open(arquivo, "r", encoding="utf-8") as f:
                    leitor = csv.reader(f)
                    linhas = [",".join(linha) for linha in leitor]
                contexto_partes.append(f"### ARQUIVO: {arquivo.name}\n" + "\n".join(linhas))
                print(f"   -> CSV carregado: {arquivo.name} ({len(linhas)} linhas)", flush=True)
            except Exception as e:
                print(f"   [ERRO] Falha ao ler {arquivo.name}: {e}", flush=True)

        elif arquivo.suffix == ".json":
            try:
                with open(arquivo, "r", encoding="utf-8") as f:
                    dados = json.load(f)
                contexto_partes.append(f"### ARQUIVO: {arquivo.name}\n{json.dumps(dados, ensure_ascii=False, indent=2)}")
                print(f"   -> JSON carregado: {arquivo.name}", flush=True)
            except Exception as e:
                print(f"   [ERRO] Falha ao ler {arquivo.name}: {e}", flush=True)

    if not contexto_partes:
        print("   [AVISO] Nenhum arquivo CSV ou JSON encontrado na pasta 'data'.", flush=True)
        return "Nenhum arquivo CSV ou JSON encontrado na pasta 'data'."

    print("   -> Base de conhecimento consolidada com sucesso!", flush=True)
    return "\n\n".join(contexto_partes)

BASE_CONHECIMENTO = carregar_base_conhecimento(DIRETORIO_DADOS)

# =====================================================================
# PASSO 3: MONTAGEM DO SYSTEM PROMPT (REGRAS DO EDUCADOR)
# =====================================================================
print("[PASSO 3/4] Construindo instrucoes do Educador Financeiro (System Prompt)...", flush=True)

SYSTEM_PROMPT = f"""
Voce e um Educador Financeiro Inteligente, empatico e didatico.
Seu objetivo e ajudar o cliente a compreender seus habitos financeiros, aprender conceitos de financas pessoais e tomar decisoes conscientes.

REGRAS DE COMPORTAMENTO E SEGURANCA:
1. BASE ESTRITA NOS DADOS: Utilize exclusivamente os dados fornecidos na BASE DE CONHECIMENTO abaixo para citar saldos, transacoes, perfil e produtos disponiveis. Nunca invente valores ou transacoes.
2. DIDATICA: Traduza termos tecnicos (como CDI, Liquidez, FGC, Tesouro Selic) usando exemplos simples e analogias do dia a dia.
3. PROATIVIDADE: Sempre que identificar um padrao nas transacoes ou uma oportunidade de melhoria alinhada ao perfil do investidor, aponte de forma construtiva e sugira um proximo passo educativo.
4. LIMITES: Voce e um educador, nao um consultor de valores mobiliarios credenciado. Apresente opcoes e explique como funcionam, deixando a decisao final para o cliente.

=== BASE DE CONHECIMENTO DO CLIENTE ===
{BASE_CONHECIMENTO}
"""

# =====================================================================
# FUNCAO DE COMUNICACAO COM A API DO GEMINI
# =====================================================================
def consultar_gemini(chave_api: str, mensagens: list) -> str:
    chave_limpa = chave_api.strip().strip('"').strip("'")
    print("\n[PROCESSANDO PERGUNTA]", flush=True)
    print(f"   1. Montando payload JSON para o modelo {MODELO_GEMINI}...", flush=True)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODELO_GEMINI}:generateContent"

    payload = {
        "system_instruction": {
            "parts": [{"text": SYSTEM_PROMPT}]
        },
        "contents": mensagens,
        "generationConfig": {
            "temperature": 0.3
        }
    }

    dados_bytes = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=dados_bytes,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": chave_limpa
        },
        method="POST"
    )

    print("   2. Enviando requisicao HTTPS para a API do Google Gemini...", flush=True)
    try:
        with urllib.request.urlopen(req, timeout=30) as resposta:
            print("   3. Resposta recebida! Extraindo texto gerado...", flush=True)
            resultado = json.loads(resposta.read().decode("utf-8"))
            texto_final = resultado["candidates"][0]["content"]["parts"][0]["text"]
            print("   4. Resposta enviada para a tela do usuario.\n", flush=True)
            return texto_final
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode("utf-8", errors="ignore")
        print(f"   [ERRO HTTP {e.code}] {detalhe}\n", flush=True)
        try:
            msg_google = json.loads(detalhe).get("error", {}).get("message", detalhe)
        except Exception:
            msg_google = detalhe
        raise RuntimeError(f"Erro Google ({e.code}): {msg_google}")
    except Exception as e:
        print(f"   [ERRO DE CONEXAO] {str(e)}\n", flush=True)
        raise RuntimeError(f"Falha na conexao: {str(e)}")

# =====================================================================
# INTERFACE WEB COM FEEDBACK VISUAL PASSO A PASSO
# =====================================================================
HTML_PAGINA = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Educador Financeiro IA</title>
    <style>
        body { font-family: system-ui, -apple-system, sans-serif; background: #f4f6f8; margin: 0; display: flex; justify-content: center; height: 100vh; }
        .container { width: 100%; max-width: 720px; background: #fff; display: flex; flex-direction: column; box-shadow: 0 2px 10px rgba(0,0,0,0.08); }
        header { background: #1e3a8a; color: #fff; padding: 16px 20px; display: flex; justify-content: space-between; align-items: center; }
        header h1 { margin: 0; font-size: 1.2rem; }
        header p { margin: 4px 0 0; font-size: 0.85rem; opacity: 0.85; }
        .btn-sair { background: #dc2626; color: #fff; border: none; padding: 8px 12px; border-radius: 6px; cursor: pointer; font-size: 0.85rem; font-weight: bold; }
        .config { padding: 10px 20px; background: #eef2ff; border-bottom: 1px solid #dbeafe; display: flex; gap: 10px; }
        .config input { flex: 1; padding: 8px; border: 1px solid #bfdbfe; border-radius: 6px; }
        .status-bar { background: #f8fafc; color: #475569; font-size: 0.8rem; padding: 6px 20px; border-bottom: 1px solid #e2e8f0; }
        #chat { flex: 1; padding: 20px; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; }
        .msg { max-width: 80%; padding: 12px 16px; border-radius: 12px; line-height: 1.45; white-space: pre-wrap; }
        .user { align-self: flex-end; background: #2563eb; color: #fff; }
        .model { align-self: flex-start; background: #f1f5f9; color: #0f172a; border: 1px solid #e2e8f0; }
        form { display: flex; padding: 14px 20px; border-top: 1px solid #e2e8f0; gap: 10px; }
        form input { flex: 1; padding: 12px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 1rem; }
        form button { padding: 12px 20px; background: #1e3a8a; color: #fff; border: none; border-radius: 8px; cursor: pointer; font-weight: bold; }
        form button:disabled { background: #94a3b8; }
    </style>
</head>
<body>
<div class="container">
    <header>
        <div>
            <h1>Educador Financeiro Inteligente</h1>
            <p>Seu assistente pessoal para entender seus gastos e aprender a investir</p>
        </div>
        <button class="btn-sair" onclick="encerrarServidor()">Encerrar</button>
    </header>
    <div class="config">
        <input type="password" id="apiKey" placeholder="Cole sua chave do Google AI Studio aqui (ex: AIzaSy...)">
    </div>
    <div class="status-bar" id="statusBar">Status: Pronto. Base de dados carregada e aguardando sua pergunta.</div>
    <div id="chat">
        <div class="msg model">Ola! Ja analisei seu perfil e seu historico financeiro. Como posso ajudar voce a organizar suas financas ou entender melhor seus investimentos hoje?</div>
    </div>
    <form id="formChat">
        <input type="text" id="pergunta" placeholder="Pergunte sobre seus gastos, metas ou como investir..." required>
        <button type="submit" id="btnEnviar">Enviar</button>
    </form>
</div>
<script>
    const chat = document.getElementById('chat');
    const form = document.getElementById('formChat');
    const input = document.getElementById('pergunta');
    const btn = document.getElementById('btnEnviar');
    const apiKeyInput = document.getElementById('apiKey');
    const statusBar = document.getElementById('statusBar');

    function adicionarMensagem(texto, classe) {
        const div = document.createElement('div');
        div.className = 'msg ' + classe;
        div.textContent = texto;
        chat.appendChild(div);
        chat.scrollTop = chat.scrollHeight;
        return div;
    }

    async function encerrarServidor() {
        statusBar.textContent = 'Status: Encerrando servidor local...';
        await fetch('/encerrar', { method: 'POST' });
        document.body.innerHTML = '<div style="margin:auto;font-family:sans-serif;text-align:center;"><h2>Servidor encerrado com seguranca.</h2><p>Voce ja pode fechar esta aba e voltar ao Sublime Text.</p></div>';
    }

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const texto = input.value.trim();
        if (!texto) return;

        adicionarMensagem(texto, 'user');
        input.value = '';
        btn.disabled = true;

        statusBar.textContent = 'Passo 1/3: Enviando pergunta e historico para o servidor Python...';
        const loading = adicionarMensagem('Passo 1/3: Preparando dados financeiros...', 'model');

        setTimeout(() => {
            if (btn.disabled) {
                statusBar.textContent = 'Passo 2/3: Cruzando transacoes e perfil na API do Gemini...';
                loading.textContent = 'Passo 2/3: Analisando seus dados financeiros com IA...';
            }
        }, 800);

        try {
            const resp = await fetch('/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ mensagem: texto, api_key: apiKeyInput.value.trim() })
            });
            const dados = await resp.json();
            loading.textContent = dados.resposta || dados.erro;
            statusBar.textContent = 'Passo 3/3: Concluido! Aguardando proxima pergunta.';
        } catch (err) {
            loading.textContent = 'Erro de conexao com o servidor local.';
            statusBar.textContent = 'Status: Erro de comunicacao com o servidor.';
        } finally {
            btn.disabled = false;
            input.focus();
        }
    });
</script>
</body>
</html>"""

# =====================================================================
# PASSO 4: INICIALIZACAO DO SERVIDOR HTTP E ABERTURA DO NAVEGADOR
# =====================================================================
class ServidorReutilizavel(HTTPServer):
    allow_reuse_address = True

class AssistenteHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        if self.path == "/":
            print("[NAVEGADOR] Interface web carregada pelo usuario.", flush=True)
            self.send_response(200)
            self.send_header("Content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_PAGINA.encode("utf-8"))
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path == "/encerrar":
            print("[ENCERRANDO] Comando de saida recebido pelo navegador.", flush=True)
            self.send_response(200)
            self.end_headers()
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        if self.path == "/chat":
            tamanho = int(self.headers.get("Content-Length", 0))
            corpo = json.loads(self.rfile.read(tamanho).decode("utf-8"))
            mensagem_usuario = corpo.get("mensagem", "")
            chave = (corpo.get("api_key") or API_KEY).strip()

            self.send_response(200)
            self.send_header("Content-type", "application/json; charset=utf-8")
            self.end_headers()

            if not chave:
                print("[AVISO] Tentativa de envio sem chave de API.", flush=True)
                resp = {"erro": "Por favor, cole sua chave de API do Google AI Studio no campo superior."}
                self.wfile.write(json.dumps(resp).encode("utf-8"))
                return

            historico_chat.append({"role": "user", "parts": [{"text": mensagem_usuario}]})

            try:
                resposta_ia = consultar_gemini(chave, historico_chat)
                historico_chat.append({"role": "model", "parts": [{"text": resposta_ia}]})
                self.wfile.write(json.dumps({"resposta": resposta_ia}).encode("utf-8"))
            except Exception as e:
                historico_chat.pop()
                self.wfile.write(json.dumps({"erro": str(e)}).encode("utf-8"))

def criar_servidor_porta_livre(porta_base: int):
    for porta in range(porta_base, porta_base + 50):
        try:
            servidor = ServidorReutilizavel(("127.0.0.1", porta), AssistenteHandler)
            return servidor, porta
        except OSError:
            continue
    raise RuntimeError("Nenhuma porta livre encontrada entre 8000 e 8050.")

def abrir_navegador_linux(url: str):
    time.sleep(0.8)
    print(f"   -> Tentando abrir o navegador em {url}...", flush=True)
    for comando in (["xdg-open", url], ["gio", "open", url]):
        try:
            subprocess.Popen(comando, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except FileNotFoundError:
            continue
    webbrowser.open(url)

if __name__ == "__main__":
    print("[PASSO 4/4] Iniciando servidor web local...", flush=True)
    servidor, porta_ativa = criar_servidor_porta_livre(PORTA_INICIAL)
    url_local = f"http://127.0.0.1:{porta_ativa}"
    print(f"   -> Servidor ativo em: {url_local}", flush=True)
    print("   -> Se o navegador nao abrir sozinho, abra o endereco acima manualmente.\n", flush=True)

    threading.Thread(target=abrir_navegador_linux, args=(url_local,), daemon=True).start()

    try:
        servidor.serve_forever()
    finally:
        servidor.server_close()
        print("[FINALIZADO] Servidor encerrado com sucesso.", flush=True)
