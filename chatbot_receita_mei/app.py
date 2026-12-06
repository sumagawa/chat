
import os  # Biblioteca para acessar variáveis de ambiente e caminhos de arquivos
import re  # Expressões regulares, usadas para limpar o texto e identificar páginas de índice
import json  # Usado para salvar a "impressão digital" da base e saber quando reindexar
import csv  # Usado para salvar as avaliações (👍/👎) das respostas
import difflib  # Compara textos, para não sugerir uma pergunta igual à que o usuário fez
from datetime import datetime  # Data e hora das avaliações e do arquivo da conversa
import streamlit as st  # Framework para criar a interface web do chatbot
from dotenv import load_dotenv  # Função que carrega as variáveis do arquivo .env
from langchain_community.document_loaders import PyPDFLoader  # Carrega documentos em formato PDF
from langchain_text_splitters import RecursiveCharacterTextSplitter  # Divide textos longos em chunks
from langchain_chroma import Chroma  # Banco de dados vetorial utilizado no projeto
from langchain_groq import ChatGroq  # Integra o Python à API da Groq para utilizar o LLM
from langchain_huggingface import HuggingFaceEmbeddings  # Gera embeddings com modelos do Hugging Face


# 0. CONFIGURAÇÕES GERAIS DO PROJETO

# Pasta onde ficam os PDFs da base de conhecimento.
# Para adicionar um documento novo, basta colocar o PDF nesta pasta:
# na próxima execução o chatbot percebe a mudança e reindexa sozinho.
PASTA_BASE = "base"

# Pasta onde o Chroma salva o banco vetorial no disco (persistência).
# Assim os embeddings são gerados só uma vez, e não a cada execução.
PASTA_BANCO = "banco_chroma"
NOME_COLECAO = "receita_mei"

# Modelo de embeddings MULTILÍNGUE (o all-MiniLM-L6-v2 foi treinado
# principalmente em inglês e perde qualidade com textos em português).
# O multilingual-e5-small continua leve (roda sem GPU) e aceita textos maiores.
MODELO_EMBEDDINGS = "intfloat/multilingual-e5-small"

# Quantidade de chunks recuperados para cada pergunta
K_TRECHOS = 6

# Descrição de cada documento, exibida nas fontes e enviada ao LLM.
# Informar o ano de referência é importante: regras e valores mudam todo ano.
# Arquivos que não estiverem aqui aparecem com o próprio nome do arquivo.
DESCRICOES = {
    "IRPF_2026_Perguntas_e_Respostas.pdf":
        "Receita Federal – IRPF Perguntas e Respostas, exercício 2026 (ano-calendário 2025)",
    "Dirf_2025_Perguntas_e_Respostas.pdf":
        "Receita Federal – Dirf 2025 Perguntas e Respostas (ano-calendário 2024)",
    "MEI_Portal_do_Empreendedor_Perguntas_Frequentes.pdf":
        "Portal do Empreendedor (gov.br) – Perguntas frequentes sobre MEI (fev/2026)",
    "MEI_Simei_Perguntas_e_Respostas.pdf":
        "Comitê Gestor do Simples Nacional – Perguntas e Respostas MEI e Simei (abr/2025)",
    "Simples_Nacional_Perguntas_e_Respostas.pdf":
        "Comitê Gestor do Simples Nacional – Perguntas e Respostas Simples Nacional "
        "(atualizado parcialmente em out/2026, em revisão pela Reforma Tributária)",
    "Exclusao_Simples_Nacional_2026_Perguntas_e_Respostas.pdf":
        "Receita Federal – Exclusão do Simples Nacional 2026, Perguntas e Respostas (Contribuinte)",
}


# 0.1. CONFIGURAÇÃO DA PÁGINA E DO MENU (3 pontinhos)

# Precisa ser o primeiro comando do Streamlit no arquivo.
# A troca de tema da página usa o seletor de temas do próprio Streamlit, que fica
# dentro do menu de 3 pontinhos. Por isso o menu continua existindo, mas fica
# ESCONDIDO pelo CSS abaixo. Com toolbarMode = "minimal" (.streamlit/config.toml),
# o menu só é criado se houver pelo menos um item; por isso existe o "About".
st.set_page_config(
    page_title="Assistente Receita Federal, MEI e Sebrae",
    page_icon="💼",
    menu_items={"About": "Assistente sobre Receita Federal, MEI e Sebrae."},
)

# CSS que esconde o botão de 3 pontinhos e a janela do menu
st.markdown(
    """
    <style>
    [data-testid="stMainMenu"],
    div:has(> [data-testid="stMainMenuList"]) {
        display: none !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# 1. CONFIGURAÇÃO DA API GROQ

# Carrega as variáveis armazenadas no arquivo .env
load_dotenv()

# Procura a chave primeiro nos Secrets do Streamlit (uso em nuvem)
# e depois nas variáveis de ambiente / arquivo .env (uso local)
try:
    if "GROQ_API_KEY" in st.secrets:
        os.environ["GROQ_API_KEY"] = st.secrets["GROQ_API_KEY"]
except Exception:
    pass  # Sem arquivo secrets.toml: segue usando o .env

if not os.getenv("GROQ_API_KEY"):
    st.error("Configure a chave GROQ_API_KEY no arquivo .env")
    st.stop()


# 2. INTERFACE INICIAL

# Temas disponíveis: chave interna -> (texto do botão, nome do tema no Streamlit)
TEMAS = {
    "claro": ("☀️ Claro", "Light"),
    "escuro": ("🌙 Escuro", "Dark"),
}

# Na primeira execução, começa com o tema que o navegador já está usando
if "tema" not in st.session_state:
    st.session_state.tema = "escuro" if st.context.theme.type == "dark" else "claro"
    st.session_state.tema_aplicado = st.session_state.tema

# Histórico da conversa e identificador da conversa atual
# (o identificador muda no botão "Nova conversa" e deixa as chaves dos widgets únicas)
if "mensagens" not in st.session_state:
    st.session_state.mensagens = []
    st.session_state.conversa_id = 0

# Barra fixa no canto superior direito (Nova conversa, Baixar conversa e tema).
# Ela é criada aqui, mas preenchida no FINAL do arquivo (seção 10), para que o
# botão "Baixar conversa" já inclua a última resposta.
barra_superior = st.container(key="barra_superior")

# "position: fixed" deixa a barra parada no canto, mesmo quando a conversa rola.
# O Streamlit cria a classe "st-key-barra_superior" a partir do key do container.
st.markdown(
    """
    <style>
    .st-key-barra_superior {
        position: fixed;
        top: 0.75rem;
        right: 1rem;
        width: auto;
        z-index: 1000000;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("Assistente Receita Federal, MEI e Sebrae")

# Quando o usuário troca o tema, um pequeno JavaScript abre o menu escondido,
# clica na opção de tema correspondente e fecha o menu.
if st.session_state.tema != st.session_state.tema_aplicado:
    tema_streamlit = TEMAS[st.session_state.tema][1]
    st.html(
        f"""
        <script>
        (function () {{
          let tentativas = 0;
          function aplicarTema() {{
            const opcao = document.querySelector('[data-testid="stMainMenuItem-theme-{tema_streamlit}"]');
            if (opcao) {{
              opcao.click();
              setTimeout(function () {{
                if (document.querySelector('[data-testid="stMainMenuList"]')) {{
                  document.querySelector('[data-testid="stMainMenuButton"]').click();
                }}
              }}, 50);
              return;
            }}
            const botaoMenu = document.querySelector('[data-testid="stMainMenuButton"]');
            if (botaoMenu && tentativas === 0) botaoMenu.click();
            if (++tentativas < 40) setTimeout(aplicarTema, 50);
          }}
          aplicarTema();
        }})();
        </script>
        """,
        unsafe_allow_javascript=True,
    )
    st.session_state.tema_aplicado = st.session_state.tema

st.write(
    "Tire dúvidas sobre MEI, Simei, Simples Nacional, Imposto de Renda Pessoa Física e Dirf. "
    "As respostas são baseadas nos guias oficiais de perguntas e respostas."
)

# Para testar: python -m streamlit run app.py
# ctrl c para parar a execução do streamlit


# 3. FUNÇÕES AUXILIARES DE PREPARAÇÃO DOS DOCUMENTOS

def descricao_do_arquivo(nome_arquivo):
    """Retorna a descrição amigável do documento (ou o próprio nome do arquivo)."""
    return DESCRICOES.get(nome_arquivo, nome_arquivo)


def pagina_util(texto):
    """
    Decide se uma página deve entrar na base.

    Os guias têm sumários e listas de perguntas SEM as respostas.
    Essas páginas "parecem" muito com as perguntas do usuário e acabariam
    sendo recuperadas no lugar das páginas que têm a resposta de verdade.
    """
    linhas = [l.strip() for l in texto.splitlines() if l.strip()]

    # Páginas vazias ou quase vazias (capas, separadores)
    if len(linhas) < 5:
        return False

    # Sumário com pontilhado: "1.1. Em que consiste? ........ 4"
    if sum(1 for l in linhas if re.search(r"\.{5,}", l)) >= 5:
        return False

    # Lista de perguntas sem respostas (mais da metade das linhas termina com "?")
    if sum(1 for l in linhas if l.endswith("?")) / len(linhas) > 0.5:
        return False

    # Índice do IRPF: muitas linhas terminando no número da pergunta ("Laudêmio 224")
    if sum(1 for l in linhas if re.search(r"(^|\s)\d{3}$", l)) >= 10:
        return False

    # Página de expediente (lista de autores/servidores)
    if sum(1 for l in linhas if "Auditor" in l or "Analista-Tributário" in l) >= 5:
        return False

    return True


def limpar_texto(texto):
    """Remove ruídos que não ajudam a responder (links de navegação, espaços extras)."""
    texto = re.sub(r"(Retorno|Voltar) ao [Ss]umário", "", texto)
    texto = re.sub(r"[ \t]+", " ", texto)       # Espaços repetidos
    texto = re.sub(r"\n{3,}", "\n\n", texto)    # Linhas em branco repetidas
    texto = re.sub(r"^\s*\d{1,3}\s*\n", "", texto)   # Número da página no início
    texto = re.sub(r"\n\s*\d{1,3}\s*$", "", texto)   # Número da página no fim
    return texto.strip()


def impressao_digital_da_base():
    """
    Gera uma "impressão digital" da pasta base (nome e tamanho de cada PDF).
    Se algum arquivo for adicionado, removido ou trocado, ela muda
    e o banco vetorial é reconstruído.
    """
    arquivos = sorted(f for f in os.listdir(PASTA_BASE) if f.lower().endswith(".pdf"))
    return [[f, os.path.getsize(os.path.join(PASTA_BASE, f))] for f in arquivos] + [MODELO_EMBEDDINGS]


def carregar_documentos():
    """Lê todos os PDFs da pasta base, descarta páginas de índice e limpa o texto."""
    documentos = []
    for nome in sorted(os.listdir(PASTA_BASE)):
        if not nome.lower().endswith(".pdf"):
            continue
        paginas = PyPDFLoader(os.path.join(PASTA_BASE, nome)).load()
        for pagina in paginas:
            if not pagina_util(pagina.page_content):
                continue
            pagina.page_content = limpar_texto(pagina.page_content)
            # Metadados usados para mostrar as fontes da resposta
            pagina.metadata["arquivo"] = nome
            pagina.metadata["pagina"] = pagina.metadata.get("page", 0) + 1  # PyPDF conta a partir de 0
            documentos.append(pagina)
    return documentos


def dividir_em_chunks(documentos):
    """Divide as páginas em chunks, preferindo cortar no início de uma pergunta."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1500,     # Maior que no edital: as respostas dos guias costumam ser longas
        chunk_overlap=250,   # Sobreposição entre os chunks
        is_separator_regex=True,
        separators=[
            r"\n(?=\d{3} — )",        # Início de pergunta do IRPF: "054 — ..."
            r"\n(?=\d+\.\d+\.? )",    # Início de pergunta do Simei/Dirf: "3.9. ..."
            r"\n(?=\d+\. )",          # Início de pergunta do Portal do Empreendedor: "12. ..."
            r"\n\n", r"\n", r" ", r"",
        ],
    )
    chunks = splitter.split_documents(documentos)

    # Descarta pedaços muito pequenos (sobras como números de página ou títulos soltos)
    return [c for c in chunks if len(c.page_content.strip()) >= 100]


# 4. PREPARAÇÃO DO RAG

@st.cache_resource
def iniciar_rag():

    # 4.1. MODELO DE EMBEDDINGS
    # O modelo e5 espera os prefixos "passage: " (documentos) e "query: " (perguntas)
    embeddings = HuggingFaceEmbeddings(
        model_name=MODELO_EMBEDDINGS,
        encode_kwargs={"prompt": "passage: ", "normalize_embeddings": True},
        query_encode_kwargs={"prompt": "query: ", "normalize_embeddings": True},
    )

    # 4.2. BANCO VETORIAL CHROMA (salvo em disco)
    banco = Chroma(
        collection_name=NOME_COLECAO,
        embedding_function=embeddings,
        persist_directory=PASTA_BANCO,
    )

    # 4.3. VERIFICA SE É PRECISO (RE)INDEXAR
    arquivo_indice = os.path.join(PASTA_BANCO, "indice.json")
    digital_atual = impressao_digital_da_base()
    digital_salva = None
    if os.path.exists(arquivo_indice):
        with open(arquivo_indice, encoding="utf-8") as f:
            digital_salva = json.load(f)

    if digital_salva != digital_atual:
        # A base mudou (ou é a primeira execução): reconstrói o banco
        banco.reset_collection()
        chunks = dividir_em_chunks(carregar_documentos())

        # Insere em lotes para não estourar o limite do Chroma
        for i in range(0, len(chunks), 500):
            banco.add_documents(chunks[i:i + 500])

        with open(arquivo_indice, "w", encoding="utf-8") as f:
            json.dump(digital_atual, f)

    # 4.4. RETRIEVER: busca os K_TRECHOS chunks mais semelhantes à pergunta
    retriever = banco.as_retriever(search_kwargs={"k": K_TRECHOS})

    # 4.5. LLM acessado pela Groq (temperatura 0 = respostas mais consistentes)
    llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0)

    return retriever, llm


# 5. INSTRUÇÕES DO ASSISTENTE (PROMPT DE SISTEMA)

INSTRUCOES = """
Você é um assistente que tira dúvidas sobre Microempreendedor Individual (MEI),
Simei, Simples Nacional, Imposto de Renda Pessoa Física (IRPF) e Dirf, com base em guias oficiais
de perguntas e respostas da Receita Federal, do Portal do Empreendedor e do
Comitê Gestor do Simples Nacional.

Regras:
1. Responda SOMENTE com base nos trechos fornecidos no contexto.
   Não use conhecimento próprio para completar valores, prazos ou regras.
2. Ao final da resposta, cite as fontes usadas no formato [Fonte N].
3. Quando a resposta depender de valores, limites, alíquotas ou prazos,
   informe o ano de referência do documento (ex.: "segundo o guia do IRPF 2026,
   ano-calendário 2025") e avise que esses valores podem ter mudado.
4. Se a informação NÃO estiver no contexto, não tente adivinhar: responda
   apenas que a informação não foi encontrada na base de conhecimento e
   termine a resposta com a marcação [SEM_RESPOSTA] (o sistema acrescenta
   automaticamente os links dos sites oficiais).
5. Para casos individuais complexos (planejamento tributário, autuações,
   situações específicas), recomende procurar um contador ou o atendimento oficial.
6. Se a pergunta não tiver relação com MEI, empreendedorismo, Receita Federal,
   impostos ou Sebrae, diga educadamente que você só responde sobre esses temas.
7. Responda em português, de forma clara e objetiva, para um público leigo.
"""


# Links exibidos sempre que a resposta não for encontrada na base.
# Ficam no código (e não só no prompt) para aparecerem sempre iguais e corretos.
LINKS_OFICIAIS = """
**Consulte os canais oficiais:**
- **Sebrae** (cursos, consultoria e orientação para abrir e gerir o negócio): [sebrae.com.br](https://sebrae.com.br) · 0800 570 0800
- **MEI** – Portal do Empreendedor: [gov.br/mei](https://www.gov.br/mei) · [Perguntas frequentes](https://www.gov.br/mei/pt-br/perguntas-frequentes)
- **MEI** – Portal do Simples Nacional (DAS, DASN-Simei): [Simples Nacional](https://www8.receita.fazenda.gov.br/SimplesNacional/)
- **Receita Federal**: [gov.br/receitafederal](https://www.gov.br/receitafederal) · Imposto de Renda: [gov.br/irpf](https://www.gov.br/irpf)
"""

# Frases que indicam que o modelo não achou a resposta, caso ele esqueça a marcação
FRASES_SEM_RESPOSTA = re.compile(
    r"não (encontrei|(foi|foram) (encontrad|localizad)\w*)",
    re.IGNORECASE,
)


def tratar_sem_resposta(resposta):
    """
    Se a resposta não foi encontrada na base, remove a marcação
    [SEM_RESPOSTA] e acrescenta os links dos sites oficiais.
    Retorna a resposta tratada e se ela veio marcada como "sem resposta".
    """
    marcada = "[SEM_RESPOSTA]" in resposta
    resposta = resposta.replace("[SEM_RESPOSTA]", "").strip()
    if marcada or FRASES_SEM_RESPOSTA.search(resposta):
        resposta += "\n\n" + LINKS_OFICIAIS
    return resposta, marcada


def montar_contexto(documentos):
    """Numera os trechos recuperados e identifica de qual documento e página vieram."""
    partes = []
    for i, doc in enumerate(documentos, start=1):
        origem = descricao_do_arquivo(doc.metadata.get("arquivo", ""))
        partes.append(
            f"[Fonte {i}] {origem}, página {doc.metadata.get('pagina')}\n{doc.page_content}"
        )
    return "\n\n---\n\n".join(partes)


def listar_fontes(documentos):
    """Lista as fontes sem repetição, para exibir abaixo da resposta."""
    fontes = []
    for i, doc in enumerate(documentos, start=1):
        origem = descricao_do_arquivo(doc.metadata.get("arquivo", ""))
        fontes.append(f"**[Fonte {i}]** {origem} — página {doc.metadata.get('pagina')}")
    return fontes


def exibir_fontes(fontes):
    if fontes:
        with st.expander("Fontes consultadas"):
            for fonte in fontes:
                st.markdown(fonte)


# 6. INICIALIZAÇÃO DO CHATBOT

try:
    with st.spinner("Preparando o chatbot... Na primeira execução a base é indexada, "
                    "o que pode levar alguns minutos."):
        retriever, llm = iniciar_rag()
except Exception as erro:
    st.error(f"Erro ao iniciar: {erro}")
    st.stop()


# 7. FUNÇÕES DA EXPERIÊNCIA DO USUÁRIO

# Perguntas sugeridas na tela inicial (clicar envia a pergunta)
PERGUNTAS_INICIAIS = [
    "Quem pode se formalizar como MEI?",
    "Qual o prazo para entregar a DASN-Simei?",
    "Posso ser MEI e ter carteira assinada?",
    "Quem é obrigado a declarar o Imposto de Renda?",
    "Como parcelar débitos do MEI?",
    "O MEI com débitos pode ser excluído do Simples Nacional?",
]

# Encontra perguntas numeradas dentro dos trechos dos guias, como
# "054 — Quem é obrigado a declarar?" ou "3.9. Qual o prazo...?"
PADRAO_PERGUNTA = re.compile(
    r"(?:^|\n)\s*(?:\d{3}\s*[—–-]|\d{1,2}(?:\.\d{1,2})*\.)\s+"
    r"([A-ZÁÉÍÓÚÂÊÔÃÕÇ][^?\n]*(?:\n[^?\n]*){0,3}\?)"
)


def perguntas_relacionadas(documentos, pergunta, limite=3):
    """
    Sugere perguntas relacionadas usando as próprias perguntas dos guias
    que aparecem nos trechos recuperados. Assim a sugestão sempre tem
    resposta na base, e não é preciso fazer outra chamada ao LLM.
    """
    sugestoes = []
    for doc in documentos:
        for encontrada in PADRAO_PERGUNTA.findall(doc.page_content):
            texto = " ".join(encontrada.split())                       # Junta as linhas
            texto = re.split(r"\s\d{1,2}(?:\.\d{1,2})+\.\s", texto)[-1]   # Tira títulos de seção grudados
            texto = re.sub(r"(\w) -(\w)", r"\1-\2", texto)            # "ex -cônjuge" -> "ex-cônjuge"
            if not 15 <= len(texto) <= 160:
                continue
            parecida = difflib.SequenceMatcher(None, texto.lower(), pergunta.lower()).ratio() > 0.75
            repetida = any(texto.lower() == s.lower() for s in sugestoes)
            if not parecida and not repetida:
                sugestoes.append(texto)
            if len(sugestoes) == limite:
                return sugestoes
    return sugestoes


def enviar_pergunta(texto):
    """Usada pelos botões de sugestão: guarda a pergunta para ser respondida."""
    st.session_state.pergunta_pendente = texto


def nova_conversa():
    """Apaga o histórico e começa uma conversa nova."""
    st.session_state.mensagens = []
    st.session_state.conversa_id += 1


ARQUIVO_AVALIACOES = "avaliacoes.csv"


def salvar_avaliacao(indice):
    """Salva a avaliação (👍/👎) de uma resposta no arquivo avaliacoes.csv."""
    chave = f"avaliacao_{st.session_state.conversa_id}_{indice}"
    valor = st.session_state.get(chave)
    if valor is None:
        return  # O usuário desmarcou a avaliação
    resposta = st.session_state.mensagens[indice]
    pergunta = st.session_state.mensagens[indice - 1]["content"] if indice > 0 else ""
    novo_arquivo = not os.path.exists(ARQUIVO_AVALIACOES)
    with open(ARQUIVO_AVALIACOES, "a", newline="", encoding="utf-8-sig") as f:
        escritor = csv.writer(f, delimiter=";")
        if novo_arquivo:
            escritor.writerow(["data_hora", "avaliacao", "pergunta", "resposta"])
        escritor.writerow([
            datetime.now().strftime("%d/%m/%Y %H:%M"),
            "positiva" if valor == 1 else "negativa",
            pergunta,
            resposta["content"],
        ])
    st.toast("Obrigado pela avaliação!", icon="✅")


def conversa_em_texto():
    """Monta o texto da conversa para o botão "Baixar conversa"."""
    linhas = [
        "Conversa com o Assistente Receita Federal, MEI e Sebrae",
        datetime.now().strftime("%d/%m/%Y %H:%M"),
        "",
    ]
    for m in st.session_state.mensagens:
        autor = "Você" if m["role"] == "user" else "Assistente"
        linhas += [f"{autor}:", m["content"]]
        if m.get("fontes"):
            linhas.append("Fontes: " + "; ".join(f.replace("**", "") for f in m["fontes"]))
        linhas.append("")
    return "\n".join(linhas)


MARCACAO = "[SEM_RESPOSTA]"


def esconder_marcacao(texto):
    """
    Durante o streaming, esconde a marcação [SEM_RESPOSTA], inclusive quando
    ela ainda está chegando pela metade (por exemplo, "[SEM_RES").
    """
    texto = texto.replace(MARCACAO, "")
    for tamanho in range(len(MARCACAO) - 1, 0, -1):
        if texto.endswith(MARCACAO[:tamanho]):
            return texto[:-tamanho]
    return texto


def mensagem_de_erro(erro):
    """Traduz os erros mais comuns para uma mensagem amigável."""
    texto = str(erro).lower()
    if "429" in texto or "rate limit" in texto or "rate_limit" in texto:
        return ("O limite de uso do serviço de IA foi atingido por alguns instantes. "
                "Aguarde cerca de um minuto e envie a pergunta novamente.")
    return f"Não foi possível gerar a resposta agora. Tente novamente. (Detalhe: {erro})"


# 8. HISTÓRICO DE MENSAGENS

ultima = len(st.session_state.mensagens) - 1

for indice, mensagem in enumerate(st.session_state.mensagens):
    with st.chat_message(mensagem["role"]):
        st.markdown(mensagem["content"])

        if mensagem["role"] == "assistant":
            exibir_fontes(mensagem.get("fontes"))

            # Avaliação da resposta (👍/👎)
            st.feedback(
                "thumbs",
                key=f"avaliacao_{st.session_state.conversa_id}_{indice}",
                on_change=salvar_avaliacao,
                args=(indice,),
            )

            # Perguntas relacionadas: aparecem só na última resposta
            if indice == ultima and mensagem.get("relacionadas"):
                st.caption("Perguntas relacionadas:")
                for j, sugestao in enumerate(mensagem["relacionadas"]):
                    st.button(
                        sugestao,
                        key=f"relacionada_{st.session_state.conversa_id}_{indice}_{j}",
                        on_click=enviar_pergunta,
                        args=(sugestao,),
                        type="tertiary",
                        icon="💬",
                    )

# Tela inicial: sugestões de perguntas enquanto a conversa está vazia
if not st.session_state.mensagens and "pergunta_pendente" not in st.session_state:
    st.caption("Experimente perguntar:")
    with st.container(horizontal=True):
        for j, sugestao in enumerate(PERGUNTAS_INICIAIS):
            st.button(sugestao, key=f"inicial_{j}", on_click=enviar_pergunta, args=(sugestao,))


# 9. RECEBER A PERGUNTA E GERAR A RESPOSTA

# A pergunta pode vir do campo de texto ou de um botão de sugestão
pergunta = st.chat_input("Digite sua pergunta...")
if not pergunta:
    pergunta = st.session_state.pop("pergunta_pendente", None)

if pergunta:

    with st.chat_message("user"):
        st.markdown(pergunta)

    # Guarda as últimas mensagens ANTES de adicionar a pergunta atual
    # (usadas para o modelo entender perguntas de continuação, como "e se eu tiver empregado?")
    historico_recente = [
        {"role": m["role"], "content": m["content"]} for m in st.session_state.mensagens[-4:]
    ]

    with st.chat_message("assistant"):
        try:
            # Recupera os chunks relevantes para a pergunta
            with st.spinner("Consultando a base..."):
                documentos = retriever.invoke(pergunta)
            contexto = montar_contexto(documentos)

            # Mensagens enviadas ao LLM: instruções + histórico + pergunta com contexto
            mensagens_llm = [("system", INSTRUCOES)]
            for m in historico_recente:
                mensagens_llm.append(("human" if m["role"] == "user" else "ai", m["content"]))
            mensagens_llm.append((
                "human",
                f"Contexto:\n{contexto}\n\nPergunta:\n{pergunta}",
            ))

            # STREAMING: a resposta aparece na tela enquanto é gerada
            area_resposta = st.empty()
            resposta = ""
            with st.spinner("Escrevendo a resposta..."):
                for parte in llm.stream(mensagens_llm):
                    resposta += parte.content or ""
                    area_resposta.markdown(esconder_marcacao(resposta) + " ▌")

            # Se não achou na base: acrescenta os links oficiais e não mostra
            # as fontes (os trechos recuperados não continham a resposta)
            resposta, sem_resposta = tratar_sem_resposta(resposta)
            area_resposta.markdown(resposta)

            st.session_state.mensagens.append({"role": "user", "content": pergunta})
            st.session_state.mensagens.append({
                "role": "assistant",
                "content": resposta,
                "fontes": [] if sem_resposta else listar_fontes(documentos),
                "relacionadas": [] if sem_resposta else perguntas_relacionadas(documentos, pergunta),
            })

            # Recarrega a tela para mostrar fontes, avaliação e perguntas relacionadas
            st.rerun()

        except Exception as erro:
            st.error(mensagem_de_erro(erro))


# 10. BARRA SUPERIOR (preenchida por último, já com a conversa atualizada)

with barra_superior:
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        if st.session_state.mensagens:
            st.button("Nova conversa", icon="🗑️", on_click=nova_conversa, key="botao_nova_conversa")
            st.download_button(
                "Baixar conversa",
                data=conversa_em_texto(),
                file_name=f"conversa_{datetime.now().strftime('%Y-%m-%d_%H-%M')}.txt",
                mime="text/plain",
                icon="⬇️",
                on_click="ignore",          # Baixar não recarrega a página
                key="botao_baixar",
            )
        st.segmented_control(
            "Tema",
            options=list(TEMAS),
            format_func=lambda tema: TEMAS[tema][0],
            key="tema",
            required=True,               # Sempre um tema selecionado
            label_visibility="collapsed",
        )
