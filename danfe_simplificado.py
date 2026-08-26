"""
Gerador de DANFE Simplificado (formato etiqueta) — Sistema Filmaeu.

Este NÃO é o DANFE "completo" (aquele documento A4 cheio de tabelas de
impostos, usado por quem recebe a nota para escrituração fiscal). É o
"DANFE Simplificado", um resumo compacto pensado pra ir colado na própria
caixa/embalagem — mesmo formato que a Filmaeu já usava manualmente pelo
site danfeonline.com.br. Contém: dados de emissão da nota, emitente,
código de barras + chave de acesso, número de protocolo de autorização,
destinatário e informações complementares.

O DANFE em si (completo ou simplificado) não é o que dá validade fiscal à
nota — quem garante isso é a nota estar autorizada na SEFAZ; o papel é só
a representação visual, pensada aqui pra ir colada na caixa/embalagem.
"""

import re
import xml.etree.ElementTree as ET
from datetime import datetime
from io import BytesIO

from reportlab.lib.pagesizes import inch
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.graphics.barcode.code128 import Code128

NS = {"nfe": "http://www.portalfiscal.inf.br/nfe"}

LARGURA_PAGINA = 4 * inch
ALTURA_PAGINA = 6 * inch
MARGEM = 4 * mm


def _texto(el, caminho, padrao=""):
    if el is None:
        return padrao
    achado = el.find(caminho, NS)
    if achado is None or achado.text is None:
        return padrao
    return achado.text.strip()


def _formatar_cnpj_cpf(doc):
    d = re.sub(r"\D", "", doc or "")
    if len(d) == 14:
        return f"{d[0:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:14]}"
    if len(d) == 11:
        return f"{d[0:3]}.{d[3:6]}.{d[6:9]}-{d[9:11]}"
    return doc or ""


def _formatar_fone(fone):
    d = re.sub(r"\D", "", fone or "")
    if len(d) == 0:
        return ""
    if len(d) <= 8:
        return d
    ddd = d[:2]
    resto = d[2:]
    if len(resto) == 9:
        return f"({ddd}) {resto[0:5]}-{resto[5:]}"
    return f"({ddd}) {resto[0:4]}-{resto[4:]}"


def _formatar_chave_em_grupos(chave):
    return " ".join(chave[i:i + 4] for i in range(0, len(chave), 4))


def _formatar_data_hora(iso_str):
    if not iso_str:
        return ""
    try:
        limpo = iso_str[:19]
        dt = datetime.strptime(limpo, "%Y-%m-%dT%H:%M:%S")
        return dt.strftime("%d/%m/%Y %H:%M:%S")
    except Exception:
        return iso_str


def _tipo_nfe_descricao(tpNF):
    return "1 - Saída" if str(tpNF).strip() == "1" else "0 - Entrada"


def _extrair_dados(xml_conteudo):
    root = ET.fromstring(xml_conteudo)

    inf_nfe = root.find(".//nfe:infNFe", NS)
    if inf_nfe is None:
        raise ValueError("XML não parece ser uma NFe válida (tag infNFe não encontrada).")

    chave = ""
    id_attr = inf_nfe.get("Id", "")
    if id_attr:
        chave = re.sub(r"\D", "", id_attr)

    ide = inf_nfe.find("nfe:ide", NS)
    emit = inf_nfe.find("nfe:emit", NS)
    ender_emit = emit.find("nfe:enderEmit", NS) if emit is not None else None
    dest = inf_nfe.find("nfe:dest", NS)
    ender_dest = dest.find("nfe:enderDest", NS) if dest is not None else None
    inf_adic = inf_nfe.find("nfe:infAdic", NS)

    inf_prot = root.find(".//nfe:protNFe/nfe:infProt", NS)
    if not chave:
        chave = re.sub(r"\D", "", _texto(inf_prot, "nfe:chNFe"))

    return {
        "nNF": _texto(ide, "nfe:nNF"),
        "serie": _texto(ide, "nfe:serie"),
        "tpNF": _texto(ide, "nfe:tpNF", "1"),
        "chave": chave,
        "protocolo": _texto(inf_prot, "nfe:nProt"),
        "dh_recbto": _formatar_data_hora(_texto(inf_prot, "nfe:dhRecbto")),
        "emit_nome": _texto(emit, "nfe:xNome"),
        "emit_doc": _formatar_cnpj_cpf(_texto(emit, "nfe:CNPJ") or _texto(emit, "nfe:CPF")),
        "emit_ie": _texto(emit, "nfe:IE"),
        "emit_end": _texto(ender_emit, "nfe:xLgr") + (", " + _texto(ender_emit, "nfe:nro") if _texto(ender_emit, "nfe:nro") else ""),
        "emit_bairro": _texto(ender_emit, "nfe:xBairro"),
        "emit_mun": _texto(ender_emit, "nfe:xMun"),
        "emit_uf": _texto(ender_emit, "nfe:UF"),
        "emit_fone": _formatar_fone(_texto(ender_emit, "nfe:fone")),
        "dest_nome": _texto(dest, "nfe:xNome"),
        "dest_doc": _formatar_cnpj_cpf(_texto(dest, "nfe:CNPJ") or _texto(dest, "nfe:CPF")),
        "dest_ie": _texto(dest, "nfe:IE"),
        "dest_end": _texto(ender_dest, "nfe:xLgr") + (", " + _texto(ender_dest, "nfe:nro") if _texto(ender_dest, "nfe:nro") else ""),
        "dest_bairro": _texto(ender_dest, "nfe:xBairro"),
        "dest_mun": _texto(ender_dest, "nfe:xMun"),
        "dest_uf": _texto(ender_dest, "nfe:UF"),
        # O telefone do destinatário vai sem formatação (só os dígitos), igual
        # ao layout de referência — só o do emitente é formatado com parênteses/traço.
        "dest_fone": re.sub(r"\D", "", _texto(ender_dest, "nfe:fone")),
        "info_compl": _texto(inf_adic, "nfe:infCpl"),
    }


def _quebrar_linha(c, texto, fonte, tamanho, largura_max):
    """Quebra um texto em várias linhas pra caber em largura_max, na fonte dada."""
    if not texto:
        return []
    palavras = texto.split()
    linhas, linha_atual = [], ""
    for palavra in palavras:
        candidata = (linha_atual + " " + palavra).strip()
        if c.stringWidth(candidata, fonte, tamanho) <= largura_max:
            linha_atual = candidata
        else:
            if linha_atual:
                linhas.append(linha_atual)
            linha_atual = palavra
    if linha_atual:
        linhas.append(linha_atual)
    return linhas


def gerar_danfe_simplificado(xml_conteudo):
    """Recebe o texto do XML de uma NFe autorizada e devolve os bytes do PDF
    do DANFE Simplificado (etiqueta), pronto pra imprimir/anexar na caixa."""
    d = _extrair_dados(xml_conteudo)

    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=(LARGURA_PAGINA, ALTURA_PAGINA))

    largura_util = LARGURA_PAGINA - 2 * MARGEM
    centro_x = LARGURA_PAGINA / 2
    y = ALTURA_PAGINA - MARGEM

    # Moldura externa
    c.setLineWidth(1)
    c.rect(MARGEM, MARGEM, largura_util, ALTURA_PAGINA - 2 * MARGEM)

    def linha_horizontal(y_pos):
        c.setLineWidth(0.5)
        c.line(MARGEM, y_pos, LARGURA_PAGINA - MARGEM, y_pos)

    def centralizado(texto, y_pos, fonte="Helvetica", tamanho=8):
        c.setFont(fonte, tamanho)
        c.drawCentredString(centro_x, y_pos, texto)

    # --- Título ---
    y -= 5 * mm
    centralizado("DANFE SIMPLIFICADO - ETIQUETA", y, "Helvetica-Bold", 10)
    y -= 2.5 * mm
    linha_horizontal(y)

    # --- Linha da NFe ---
    y -= 4.5 * mm
    texto_nfe = f"NFe n. {d['nNF'].zfill(9)}   Série: {d['serie'].zfill(3)}   Tipo NFe: {_tipo_nfe_descricao(d['tpNF'])}"
    centralizado(texto_nfe, y, "Helvetica", 8)
    y -= 2.5 * mm
    linha_horizontal(y)

    # --- Emitente ---
    y -= 4.5 * mm
    centralizado(d["emit_nome"], y, "Helvetica-Bold", 9)
    y -= 4 * mm
    centralizado(f"CNPJ: {d['emit_doc']}   IE: {d['emit_ie']}", y, "Helvetica", 7.5)
    y -= 3.6 * mm
    centralizado(d["emit_end"], y, "Helvetica", 7.5)
    y -= 3.6 * mm
    if d["emit_bairro"]:
        centralizado(d["emit_bairro"], y, "Helvetica", 7.5)
        y -= 3.6 * mm
    fone_emit = f"   Fone: {d['emit_fone']}" if d["emit_fone"] else ""
    centralizado(f"{d['emit_mun']}-{d['emit_uf']}{fone_emit}", y, "Helvetica", 7.5)

    # --- Código de barras + chave ---
    y -= 6 * mm
    if d["chave"] and len(d["chave"]) == 44:
        barcode = Code128(d["chave"], barHeight=13 * mm, barWidth=0.62)
        largura_barra = barcode.width
        x_barra = centro_x - largura_barra / 2
        barcode.drawOn(c, x_barra, y - 13 * mm)
        y -= 13 * mm
    y -= 4 * mm
    centralizado(_formatar_chave_em_grupos(d["chave"]), y, "Helvetica", 7.5)

    y -= 4 * mm
    centralizado(f"PROTOCOLO: {d['protocolo']} - {d['dh_recbto']}", y, "Helvetica", 7.5)
    y -= 3 * mm
    linha_horizontal(y)

    # --- Destinatário ---
    x_esq = MARGEM + 2.5 * mm
    y -= 4.5 * mm
    c.setFont("Helvetica-Oblique", 7.5)
    c.drawString(x_esq, y, "Destinatário:")
    y -= 4.3 * mm
    c.setFont("Helvetica-Bold", 9)
    c.drawString(x_esq, y, d["dest_nome"])
    y -= 4 * mm
    c.setFont("Helvetica", 7.5)
    c.drawString(x_esq, y, f"CNPJ/CPF: {d['dest_doc']}")
    y -= 3.6 * mm
    if d["dest_ie"]:
        c.drawString(x_esq, y, f"IE: {d['dest_ie']}")
        y -= 3.6 * mm
    c.drawString(x_esq, y, d["dest_end"])
    y -= 3.6 * mm
    if d["dest_bairro"]:
        c.drawString(x_esq, y, d["dest_bairro"])
        y -= 3.6 * mm
    fone_dest = f"   Fone: {d['dest_fone']}" if d["dest_fone"] else ""
    c.drawString(x_esq, y, f"{d['dest_mun']}-{d['dest_uf']}{fone_dest}")
    y -= 3 * mm
    linha_horizontal(y)

    # --- Informações complementares ---
    y -= 4.5 * mm
    c.setFont("Helvetica-Oblique", 7.5)
    c.drawString(x_esq, y, "Informações Complementares:")
    y -= 4 * mm
    c.setFont("Helvetica", 7.5)
    largura_texto = largura_util - 5 * mm
    for linha in _quebrar_linha(c, d["info_compl"], "Helvetica", 7.5, largura_texto):
        c.drawString(x_esq, y, linha)
        y -= 3.6 * mm

    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer.read()