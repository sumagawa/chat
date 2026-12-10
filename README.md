# Assistente Receita Federal, MEI e Sebrae

Este chatbot é uma adaptação do chatbot Trabalho Garantido. Ele usa o mesmo RAG: Streamlit, LangChain, Chroma, embeddings do Hugging Face e o GPT-OSS-120B pela Groq.

## Como rodar (Windows + VS Code)

**Pré-requisitos:** Python **3.11 ou 3.12**, com a opção "Add python.exe to PATH" marcada na instalação, e uma chave da Groq, que você cria em console.groq.com/keys.

1. **Extraia o zip** em uma pasta, por exemplo `C:\Users\<seu-usuário>\Desktop\chatbot_receita_mei`.
2. **Abra a pasta no VS Code:** vá em Arquivo → Abrir Pasta... e escolha `chatbot_receita_mei`. Depois abra o terminal em Terminal → Novo Terminal.
3. **Crie e ative o ambiente virtual:**
   ```
   py -3.12 -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
   O terminal deve mostrar `(venv)` no começo da linha. Se o PowerShell bloquear a ativação, rode `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` e tente de novo.
4. **Instale as bibliotecas:**
   ```
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```
5. **Configure a chave:** copie o arquivo `.env.exemplo` e renomeie a cópia para `.env`. Caso o arquivo `.env.exemplo` não exista, crie um novo arquivo chamado `.env` na mesma pasta do `app.py`. Em seguida, troque o texto de exemplo pela sua chave: `GROQ_API_KEY=gsk_...`. Não deixe espaços nem aspas.
6. **Rode o chatbot:**
   ```
   python -m streamlit run app.py
   ```
   O navegador abre em `http://localhost:8501`.

A **primeira execução demora alguns minutos**. Nela o modelo de embeddings é baixado (cerca de 470 MB) e os cerca de 1.500 trechos dos PDFs são indexados. O banco fica salvo na pasta `banco_chroma/`, então as próximas execuções abrem rápido.

**Para parar,** aperte Ctrl + C no terminal. **Para rodar de novo,** ative o ambiente com `.\venv\Scripts\Activate.ps1` e execute `python -m streamlit run app.py`.

Não use o botão ▶ (Run) do VS Code. O Streamlit precisa ser iniciado pelo comando do passo 6.

### Problemas comuns
| Mensagem | O que fazer |
|---|---|
| `Failed to build 'zstandard'` ou `No module named streamlit` | A versão do Python é nova demais (3.13 ou maior). Apague a pasta `venv`, crie o ambiente de novo com `py -3.12 -m venv venv` e reinstale as bibliotecas |
| "Configure a chave GROQ_API_KEY" | O arquivo deve se chamar exatamente `.env`, e não `.env.txt`, e ficar na mesma pasta do `app.py` |
| `ModuleNotFoundError` | O ambiente virtual não está ativado. Repita o passo 3 |
| Erro 429 ou de rate limit | A conta gratuita da Groq tem limite de uso por minuto. Espere um pouco e pergunte de novo |
| Respostas estranhas depois de trocar PDFs | Apague a pasta `banco_chroma/` e rode de novo |
| O terminal está na pasta errada | Entre na pasta onde está o arquivo `app.py` usando `cd .\chat-main\chatbot_receita_mei` e execute `python -m streamlit run app.py`. Outra opção é executar diretamente da pasta atual: `python -m streamlit run .\chat-main\chatbot_receita_mei\app.py`. |


## Interface
- **Tela inicial:** botões com perguntas sugeridas. Clicar em um deles envia a pergunta.
- **Resposta em tempo real (streaming):** o texto aparece enquanto é gerado.
- **Depois de cada resposta:** a seção "Fontes consultadas", a avaliação 👍/👎 e até 3 perguntas relacionadas. As perguntas relacionadas são tiradas dos próprios guias, então sempre têm resposta na base.
- **Avaliações:** cada 👍/👎 é salvo no arquivo `avaliacoes.csv`, na pasta do projeto. Ele abre no Excel e mostra a data, a avaliação, a pergunta e a resposta.
- **Barra fixa no canto superior direito:** botões "Nova conversa" (apaga o histórico), "Baixar conversa" (arquivo .txt) e **☀️ Claro / 🌙 Escuro**.
- **Erro de limite da Groq:** aparece uma mensagem amigável pedindo para aguardar um minuto.
- O menu de 3 pontinhos do Streamlit fica escondido, e as configurações estão em `.streamlit/config.toml`. Como não há botão Rerun, use **F5** para ver as mudanças feitas no código.
- Cada resposta mostra as **Fontes consultadas**. Quando a resposta não está na base, aparecem os links do Sebrae, do MEI e da Receita Federal.

## Como adicionar ou trocar documentos
- Coloque os PDFs na pasta `base/`. Na próxima execução o chatbot percebe a mudança e reindexa tudo sozinho.
- Para que um documento apareça com um nome amigável nas fontes, adicione o arquivo ao dicionário `DESCRICOES` no `app.py`. Informe também o ano de referência do documento, porque o assistente usa esse ano para avisar quando um valor pode estar desatualizado.
- Para forçar a reindexação, apague a pasta `banco_chroma/`.

## O que mudou em relação ao Trabalho Garantido
| Antes | Agora |
|---|---|
| 1 PDF fixo | Todos os PDFs da pasta `base/` |
| Banco recriado a cada execução | Banco salvo em disco e reindexado só quando a base muda |
| `all-MiniLM-L6-v2`, treinado principalmente em inglês | `intfloat/multilingual-e5-small`, multilíngue e ainda leve |
| Chunks de 1000/200 caracteres | Chunks de 1500/250, cortados de preferência no início de cada pergunta |
| Sumários e índices dos PDFs entravam na base | Páginas de sumário e índice são descartadas, porque só têm a pergunta e não a resposta |
| k = 5 | k = 6 |
| Sem fontes | Cada resposta mostra o documento e a página |
| Prompt simples | Regras novas: citar as fontes, avisar o ano de referência e recusar perguntas fora do tema |
| "Não localizado no edital" | Quando a resposta não está na base, o bot mostra os links do Sebrae, do MEI e da Receita Federal (definidos em `LINKS_OFICIAIS`) |
| Sem memória | As últimas 4 mensagens vão para o modelo, para entender perguntas de continuação |
