"""
Serviço de geração de DANFE a partir de XML de NF-e — Sistema Filmaeu.

O Google Apps Script não consegue rodar as bibliotecas que geram um DANFE
fiel ao layout oficial (código de barras, posição dos campos, etc.) — essas
bibliotecas existem em Python, não em JavaScript puro. Este serviço é a
"ponte": roda como um contêiner simples no Google Cloud Run, recebe o XML de
uma NF-e já autorizada (não emite nada novo, só reaproveita o XML) e devolve
o PDF do DANFE pronto.

Endpoint principal:
    POST /gerar-danfe
    Corpo (JSON): {"xml": "<conteúdo do XML da NFe como texto>"}
    Cabeçalho opcional: X-Danfe-Token: <token, se DANFE_API_TOKEN estiver configurado>
    Resposta: o PDF em si (application/pdf), ou {"sucesso": false, "erro": "..."} em caso de erro.

Endpoint de saúde (pra testar se o deploy funcionou):
    GET /
"""

import io
import os
import tempfile

from flask import Flask, jsonify, request, send_file

from brazilfiscalreport.danfe import Danfe

app = Flask(__name__)

# Token simples pra evitar que qualquer pessoa na internet use o serviço à
# toa. Configurado como variável de ambiente no Cloud Run (veja o guia de
# deploy). Se não for configurado, o serviço fica aberto — recomendado
# configurar sempre, já que o Cloud Run por padrão expõe uma URL pública.
TOKEN_ESPERADO = os.environ.get("DANFE_API_TOKEN", "")


@app.route("/", methods=["GET"])
def saude():
    """Endpoint simples pra confirmar que o serviço está de pé."""
    return jsonify({"status": "ok", "servico": "gerador-danfe-filmaeu"})


@app.route("/gerar-danfe", methods=["POST"])
def gerar_danfe():
    # Confere o token, se um foi configurado no ambiente.
    if TOKEN_ESPERADO:
        token_recebido = request.headers.get("X-Danfe-Token", "")
        if token_recebido != TOKEN_ESPERADO:
            return jsonify({"sucesso": False, "erro": "Token inválido ou ausente."}), 401

    corpo = request.get_json(silent=True) or {}
    xml_conteudo = corpo.get("xml")

    if not xml_conteudo or not isinstance(xml_conteudo, str):
        return jsonify({"sucesso": False, "erro": "Campo 'xml' ausente ou inválido no corpo da requisição."}), 400

    caminho_temp = None
    try:
        # A biblioteca brazilfiscalreport grava o PDF direto num caminho de
        # arquivo (não devolve os bytes por conta própria), então usamos um
        # arquivo temporário só pra essa geração e limpamos em seguida.
        fd, caminho_temp = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)

        danfe = Danfe(xml=xml_conteudo)
        danfe.output(caminho_temp)

        with open(caminho_temp, "rb") as arquivo_pdf:
            pdf_bytes = arquivo_pdf.read()

    except Exception as erro:
        # Qualquer erro de parsing do XML (nota mal formada, campo faltando,
        # etc.) cai aqui — devolvemos a mensagem pra aparecer no Apps Script.
        return jsonify({"sucesso": False, "erro": f"Erro ao gerar DANFE: {erro}"}), 500

    finally:
        if caminho_temp and os.path.exists(caminho_temp):
            os.remove(caminho_temp)

    # Devolve o PDF pronto. O Apps Script (via UrlFetchApp) lê isso como um
    # blob binário normal — não precisa de base64 nem de JSON aqui.
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name="danfe.pdf",
    )


if __name__ == "__main__":
    # Só usado em teste local (python main.py). No Cloud Run, quem sobe o
    # servidor é o Gunicorn, configurado no Dockerfile.
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)), debug=True)
