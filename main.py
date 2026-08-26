"""
Serviço de geração de DANFE Simplificado (etiqueta) a partir de XML de NF-e —
Sistema Filmaeu.

O Google Apps Script não consegue gerar um PDF com código de barras — essa
parte só existe em Python, não em JavaScript puro. Este serviço é a "ponte":
roda como um contêiner simples (Render/Cloud Run), recebe o XML de uma NF-e
já autorizada (não emite nada novo, só reaproveita o XML) e devolve o PDF do
DANFE Simplificado pronto — o mesmo formato compacto que a Filmaeu já usava
manualmente pelo site danfeonline.com.br, pensado pra ir colado na caixa.

A geração do PDF em si está em danfe_simplificado.py.

Endpoints:
    POST /gerar-danfe
        Corpo (JSON): {"xml": "<conteúdo do XML da NFe como texto>"}
        Resposta: o PDF em si (application/pdf).

    POST /gerar-xls
        Corpo (JSON): {"linhas": [[...], [...], ...], "nomeAba": "Export"}
        (linhas[0] é o cabeçalho; cada célula vira texto no arquivo final)
        Resposta: o .xls em si (application/vnd.ms-excel) — formato binário
        antigo de verdade (BIFF8), não um .xlsx renomeado.

    Cabeçalho opcional (nos dois): X-Danfe-Token: <token, se DANFE_API_TOKEN
    estiver configurado>. Erros vêm como {"sucesso": false, "erro": "..."}.

Endpoint de saúde (pra testar se o deploy funcionou):
    GET /
"""

import io
import os

from flask import Flask, jsonify, request, send_file

from danfe_simplificado import gerar_danfe_simplificado
from gerar_xls import gerar_xls_bytes

app = Flask(__name__)

# Token simples pra evitar que qualquer pessoa na internet use o serviço à
# toa. Configurado como variável de ambiente (veja o guia de deploy). Se não
# for configurado, o serviço fica aberto — recomendado configurar sempre, já
# que o serviço por padrão expõe uma URL pública.
TOKEN_ESPERADO = os.environ.get("DANFE_API_TOKEN", "")


@app.route("/", methods=["GET"])
def saude():
    """Endpoint simples pra confirmar que o serviço está de pé."""
    return jsonify({"status": "ok", "servico": "gerador-danfe-filmaeu"})


def _token_valido():
    """Confere o token, se um foi configurado no ambiente. Devolve True se
    pode seguir, ou já escreve a resposta 401 e devolve False."""
    if TOKEN_ESPERADO:
        token_recebido = request.headers.get("X-Danfe-Token", "")
        if token_recebido != TOKEN_ESPERADO:
            return False
    return True


@app.route("/gerar-danfe", methods=["POST"])
def gerar_danfe():
    if not _token_valido():
        return jsonify({"sucesso": False, "erro": "Token inválido ou ausente."}), 401

    corpo = request.get_json(silent=True) or {}
    xml_conteudo = corpo.get("xml")

    if not xml_conteudo or not isinstance(xml_conteudo, str):
        return jsonify({"sucesso": False, "erro": "Campo 'xml' ausente ou inválido no corpo da requisição."}), 400

    try:
        pdf_bytes = gerar_danfe_simplificado(xml_conteudo)
    except Exception as erro:
        # Qualquer erro de parsing do XML (nota mal formada, campo faltando,
        # etc.) cai aqui — devolvemos a mensagem pra aparecer no Apps Script.
        return jsonify({"sucesso": False, "erro": f"Erro ao gerar DANFE: {erro}"}), 500

    # Devolve o PDF pronto. O Apps Script (via UrlFetchApp) lê isso como um
    # blob binário normal — não precisa de base64 nem de JSON aqui.
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name="danfe.pdf",
    )


@app.route("/gerar-xls", methods=["POST"])
def gerar_xls():
    if not _token_valido():
        return jsonify({"sucesso": False, "erro": "Token inválido ou ausente."}), 401

    corpo = request.get_json(silent=True) or {}
    linhas = corpo.get("linhas")
    nome_aba = corpo.get("nomeAba", "Export")

    if not linhas or not isinstance(linhas, list):
        return jsonify({"sucesso": False, "erro": "Campo 'linhas' ausente ou inválido no corpo da requisição."}), 400

    try:
        xls_bytes = gerar_xls_bytes(linhas, nome_aba)
    except Exception as erro:
        return jsonify({"sucesso": False, "erro": f"Erro ao gerar XLS: {erro}"}), 500

    return send_file(
        io.BytesIO(xls_bytes),
        mimetype="application/vnd.ms-excel",
        as_attachment=True,
        download_name="export.xls",
    )


if __name__ == "__main__":
    # Só usado em teste local (python main.py). Em produção, quem sobe o
    # servidor é o Gunicorn, configurado no Dockerfile.
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)), debug=True)