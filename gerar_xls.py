"""
Gerador de planilha .xls "de verdade" (formato binário antigo, BIFF8) —
Sistema Filmaeu.

O Google Sheets só exporta nativamente pra .xlsx (o formato novo, baseado em
XML/zip) — não existe um "exportar .xls" pronto no Google. Esse módulo
recebe as linhas já prontas (a mesma matriz de texto que o Apps Script monta
pra exportação) e escreve um .xls binário de verdade com a biblioteca xlwt,
sem precisar passar por planilha nenhuma do Google.

Limitações do formato .xls antigo (BIFF8), caso a base cresça muito no
futuro: no máximo 65.536 linhas e 256 colunas por aba.
"""

from io import BytesIO

import xlwt

LIMITE_LINHAS_XLS = 65536
LIMITE_COLUNAS_XLS = 256


def gerar_xls_bytes(linhas, nome_aba="Export"):
    """Recebe uma lista de listas (matriz de texto, linha 0 = cabeçalho) e
    devolve os bytes de um arquivo .xls pronto."""
    if not linhas:
        raise ValueError("Nenhuma linha pra exportar.")
    if len(linhas) > LIMITE_LINHAS_XLS:
        raise ValueError(
            f"O formato .xls só suporta até {LIMITE_LINHAS_XLS} linhas por aba "
            f"(essa exportação tem {len(linhas)})."
        )

    workbook = xlwt.Workbook(encoding="utf-8")
    # Nome de aba no Excel tem limite de 31 caracteres.
    planilha = workbook.add_sheet((nome_aba or "Export")[:31])

    estilo_cabecalho = xlwt.easyxf("font: bold on; pattern: pattern solid, fore_colour gray25;")
    estilo_texto = xlwt.easyxf(num_format_str="@")  # força células como texto

    for i, linha in enumerate(linhas):
        estilo_linha = estilo_cabecalho if i == 0 else estilo_texto
        for j, valor in enumerate(linha):
            if j >= LIMITE_COLUNAS_XLS:
                break
            texto = "" if valor is None else str(valor)
            planilha.write(i, j, texto, estilo_linha)

    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return buffer.read()