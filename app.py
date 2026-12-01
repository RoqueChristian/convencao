import streamlit as st
import pandas as pd
import io
import os
import streamlit.components.v1 as components

# ==========================================
# 1. Configuração da Página e Cache
# ==========================================
st.set_page_config(page_title="Dashboard Analítico - Metas", layout="wide", initial_sidebar_state="collapsed")

def _assinatura_arquivos_dados(base_path="data"):
    """Hora de modificação de cada arquivo de origem.

    Passada como argumento para carregar_dados() para o cache invalidar
    sozinho assim que qualquer arquivo for atualizado no disco. Sem isso,
    a escolha era entre: cache (rápido, mas ignora atualizações de arquivo)
    ou sem cache (sempre atual, mas relê ~10 arquivos do disco a cada clique,
    levando ~3s por interação e dando a impressão de que os filtros "travam").
    """
    nomes = [
        "faturamento_realizado.xlsx", "meta_faturamento.xlsx", "dim_rca.xlsx",
        "dim_filial.xlsx", "dim_supervisor.xlsx", "meta_faturamento_televendas.xlsx",
        "dim_televendas.xlsx", "marcas_meta.csv", "marcas_realizado.csv",
        "meta_marcas_televendas.xlsx",
    ]
    return tuple(os.path.getmtime(os.path.join(base_path, nome)) for nome in nomes)


@st.cache_data(show_spinner="Carregando base de dados...")
def carregar_dados(assinatura):
    base_path = "data"

    # 1. Ingestão Faturamento e Dimensões
    df_fat = pd.read_excel(os.path.join(base_path, "faturamento_realizado.xlsx"))
    df_meta = pd.read_excel(os.path.join(base_path, "meta_faturamento.xlsx"))
    df_rca = pd.read_excel(os.path.join(base_path, "dim_rca.xlsx"))
    df_filial = pd.read_excel(os.path.join(base_path, "dim_filial.xlsx"))
    df_supervisor = pd.read_excel(os.path.join(base_path, "dim_supervisor.xlsx"))
    df_meta_televendas = pd.read_excel(os.path.join(base_path, "meta_faturamento_televendas.xlsx"))
    df_televendas = pd.read_excel(os.path.join(base_path, "dim_televendas.xlsx"))

    # 1.1 Ingestão Marcas Exclusivas
    df_marcas_meta = pd.read_csv(os.path.join(base_path, "marcas_meta.csv"), sep=';', decimal=',', encoding='utf-8-sig')
    df_marcas_realizado = pd.read_csv(os.path.join(base_path, "marcas_realizado.csv"), sep=';', decimal=',', encoding='utf-8-sig')
    df_marcas_meta_televendas = pd.read_excel(os.path.join(base_path, "meta_marcas_televendas.xlsx"))

    # 2. Sanitização Universal
    dfs_todas = [df_fat, df_meta, df_rca, df_filial, df_supervisor, df_meta_televendas, df_televendas, df_marcas_meta, df_marcas_realizado, df_marcas_meta_televendas]
    for df in dfs_todas:
        df.columns = [str(c).strip().lower() for c in df.columns]
        
    # 3. Padronização de Chaves
    if 'cod_telenvenda' in df_fat.columns:
        df_fat.rename(columns={'cod_telenvenda': 'cod_televenda'}, inplace=True)
    if 'cod_telenvenda' in df_marcas_realizado.columns:
        df_marcas_realizado.rename(columns={'cod_telenvenda': 'cod_televenda'}, inplace=True)
        
    # 3.1 Abstração de Métricas
    df_fat.rename(columns={'valor_venda_mes': 'valor_realizado'}, inplace=True)
    df_marcas_realizado.rename(columns={'valor_marcas_exclusivas': 'valor_realizado'}, inplace=True)
    
    if 'valor_meta_acumulado' in df_meta.columns:
        df_meta.rename(columns={'valor_meta_acumulado': 'valor_meta'}, inplace=True)
        
    df_meta_televendas.rename(columns={'cod_televendas': 'cod_televenda', 'valor_mea_televendas': 'valor_meta'}, inplace=True)
    df_marcas_meta.rename(columns={'valor_meta_exclusivas': 'valor_meta'}, inplace=True)
    df_marcas_meta_televendas.rename(columns={'valor_meta_marcas': 'valor_meta'}, inplace=True)
    
    # ==========================================
    # 🛡️ DATA QUALITY & TYPE CASTING
    # ==========================================
    # 4.1 Blindagem Numérica
    def garantir_numerico(df, coluna):
        if coluna in df.columns:
            if df[coluna].dtype == 'object':
                df[coluna] = df[coluna].astype(str).str.replace('.', '', regex=False).str.replace(',', '.', regex=False)
            df[coluna] = pd.to_numeric(df[coluna], errors='coerce').fillna(0)

    for df_temp in [df_fat, df_marcas_realizado]:
        garantir_numerico(df_temp, 'valor_realizado')
        
    for df_temp in [df_meta, df_meta_televendas, df_marcas_meta, df_marcas_meta_televendas]:
        garantir_numerico(df_temp, 'valor_meta')

    # 4.2 Blindagem de Strings
    for df_temp in [df_fat, df_marcas_realizado]:
        if 'origempedido' in df_temp.columns:
            df_temp['origempedido'] = df_temp['origempedido'].astype(str).str.strip().str.upper()

    def sanitizar_chave(df, coluna):
        if coluna in df.columns:
            df[coluna] = df[coluna].astype(str).str.strip().str.replace(r'\.0$', '', regex=True)

    for df_temp in dfs_todas:
        sanitizar_chave(df_temp, 'cod_rca')
        sanitizar_chave(df_temp, 'cod_televenda')
        sanitizar_chave(df_temp, 'cod_supervisor') # Garantia de cruzamento para os supervisores

    # 5. Transformação Temporal Adaptativa
    dicionario_tabelas = {
        "Faturamento": df_fat, "Meta RCA": df_meta, "Meta Televendas": df_meta_televendas,
        "Marcas Realizado": df_marcas_realizado, "Marcas Meta": df_marcas_meta,
        "Marcas Meta Televendas": df_marcas_meta_televendas
    }
    
    for nome, df_temp in dicionario_tabelas.items():
        if 'data' not in df_temp.columns:
            st.error(f"🚨 **Erro de Estrutura:** A coluna 'data' não foi encontrada na tabela de {nome}.")
            st.stop()
            
        if df_temp['data'].astype(str).str.contains('/').any():
            df_temp['data'] = pd.to_datetime(df_temp['data'], dayfirst=True, errors='coerce').dt.to_period('M')
        else:
            df_temp['data'] = pd.to_datetime(df_temp['data'], errors='coerce').dt.to_period('M')
    
    return df_fat, df_meta, df_rca, df_filial, df_supervisor, df_meta_televendas, df_televendas, df_marcas_meta, df_marcas_realizado, df_marcas_meta_televendas

# ==========================================
# 2. Motor de Regras de Negócio (ETL)
# ==========================================
def processar_kpis(df_fato_base, df_meta_base, df_dim_atual, visao, diagnostico=True):
    if visao == "RCA":
        origens_validas = ['FORÇA DE VENDAS', 'OPERADOR LOGÍSTICO', 'E-COMMERCE', 'PEDIDO ELETRÔNICO', 'TELEMARKETING']
        chave = 'cod_rca'
        nome_col = 'nm_rca'
    else:
        origens_validas = ['TELEMARKETING']
        chave = 'cod_televenda'
        nome_col = 'nm_televenda'

    df_fato_seguro = df_fato_base.copy()
    
    if 'origempedido' in df_fato_seguro.columns:
        df_fato_seguro['origempedido'] = df_fato_seguro['origempedido'].replace(['NAN', 'nan', ''], None)
        
        if visao == "TELEVENDAS" and chave in df_fato_seguro.columns:
            df_fato_seguro.loc[df_fato_seguro[chave].astype(str).str.replace(r'\.0$', '', regex=True) != 'nan', 'origempedido'] = 'TELEMARKETING'
        elif visao == "RCA":
            df_fato_seguro['origempedido'] = df_fato_seguro['origempedido'].fillna('FORÇA DE VENDAS')
            
        fat_filtrado = df_fato_seguro[df_fato_seguro['origempedido'].isin(origens_validas)].copy()
    else:
        fat_filtrado = df_fato_seguro.copy()

    df_meta_atual = df_meta_base.copy()
    df_dim_atual = df_dim_atual.copy()
    
    if chave in fat_filtrado.columns:
        fat_filtrado[chave] = fat_filtrado[chave].astype(str).str.replace(r'\.0$', '', regex=True)
    else:
        fat_filtrado[chave] = 'SEM_CHAVE'
        
    if chave not in df_meta_atual.columns:
        df_meta_atual[chave] = 'SEM_META'
    else:
        df_meta_atual[chave] = df_meta_atual[chave].astype(str).str.replace(r'\.0$', '', regex=True)
        
    df_dim_atual[chave] = df_dim_atual[chave].astype(str).str.replace(r'\.0$', '', regex=True)

    fat_agg = fat_filtrado.groupby([chave, 'data'])['valor_realizado'].sum().reset_index()
    meta_agg = df_meta_atual.groupby([chave, 'data'])['valor_meta'].sum().reset_index()

    #Diagnóstico ###################################################################################################
    if diagnostico:
        with st.expander(f"🛠️ AUTO-DIAGNÓSTICO: (Visão: {visao})", expanded=False):
            if df_fato_base.empty: st.error("❌ ERRO 0: Filtro de Mês vazio.")
            elif fat_filtrado.empty: st.error("❌ ERRO 1: Origem/Filtro não bateu.")
            else:
                st.success("✅ Diagnóstico estrutural OK. Dados em processamento.")

    df_kpi = pd.merge(meta_agg, fat_agg, on=[chave, 'data'], how='left')
    df_kpi['valor_realizado'] = df_kpi['valor_realizado'].fillna(0)
    
    df_kpi = df_kpi[df_kpi['valor_meta'] > 0]
    df_kpi = pd.merge(df_kpi, df_dim_atual, on=chave, how='inner')
    
    df_kpi['atingimento'] = df_kpi.apply(
        lambda row: row['valor_realizado'] / row['valor_meta'] if row['valor_meta'] > 0 else 0, 
        axis=1
    )
    
    df_kpi['nome_entidade'] = df_kpi[nome_col]
    df_kpi['filial_kpi'] = df_kpi['cod_filial'] if visao == "RCA" else df_kpi['filial']
    df_kpi = df_kpi.sort_values(by=['nome_entidade', 'data'])

    return df_kpi


def preparar_dim_televendas(df_televendas, df_meta_base):
    """Dimensão de Televendas com a filial vinda da planilha de meta ativa.

    A filial passa a seguir o cadastro feito diretamente na planilha de meta
    (cod_filial), que é a fonte mais atualizada. A dim_televendas pode estar
    desatualizada para alguns operadores (sua filial só é usada como fallback,
    quando o operador não tem meta).
    """
    df_dim = df_televendas.copy()
    if 'cod_filial' in df_meta_base.columns:
        mapa_filial_meta = (
            df_meta_base[['cod_televenda', 'cod_filial']]
            .dropna()
            .drop_duplicates(subset='cod_televenda')
            .set_index('cod_televenda')['cod_filial']
        )
        df_dim['filial'] = (
            df_dim['cod_televenda'].map(mapa_filial_meta).fillna(df_dim['filial']).astype(int)
        )
    return df_dim


# ==========================================
# 2.1 Exportação para Excel
# ==========================================
CARGOS_ORDEM = ["RCA", "Supervisor", "Televendas", "Supervisor Televendas"]


def _formatar_filial(valor):
    try:
        return str(int(float(valor)))
    except (ValueError, TypeError):
        return str(valor)


def _acumular(df_kpi, coluna_nome, coluna_filial, cargo):
    """Consolida meta/faturamento por entidade, já no layout da planilha.

    A filial de quem atende várias filiais (ex.: supervisores) sai como a
    lista das filiais dos seus subordinados, separadas por vírgula.
    """
    df = df_kpi.groupby(coluna_nome).agg(
        meta=('valor_meta', 'sum'),
        faturamento=('valor_realizado', 'sum'),
        filial=(coluna_filial, lambda s: ", ".join(sorted({_formatar_filial(v) for v in s.dropna()}, key=lambda f: (len(f), f)))),
    ).reset_index().rename(columns={coluna_nome: 'nome'})
    # Filial única vai como número (evita o aviso "número armazenado como texto" no Excel)
    df['filial'] = df['filial'].map(lambda f: int(f) if f.isdigit() else f)
    df['atingimento'] = (df['faturamento'] / df['meta']).where(df['meta'] > 0, 0)
    df = df.sort_values(by='atingimento', ascending=False).reset_index(drop=True)
    df['posicao'] = df.index + 1
    df['cargo'] = cargo
    return df


def _montar_tabela_export(indicador, dados, filiais, meses):
    """Ranking acumulado de RCAs, Supervisores e Televendas para um indicador,
    aplicando os mesmos filtros de Filial e Mês do dashboard."""
    (df_fat, df_meta, df_rca, _, df_supervisor, df_meta_tv, df_televendas,
     df_marcas_meta, df_marcas_realizado, df_marcas_meta_tv) = dados

    if indicador == "FATURAMENTO":
        df_fato, df_meta_rca, df_meta_tele = df_fat, df_meta, df_meta_tv
    else:
        df_fato, df_meta_rca, df_meta_tele = df_marcas_realizado, df_marcas_meta, df_marcas_meta_tv

    dim_tv = preparar_dim_televendas(df_televendas, df_meta_tele)

    if meses:
        df_fato = df_fato[df_fato['data'].astype(str).isin(meses)]
        df_meta_rca = df_meta_rca[df_meta_rca['data'].astype(str).isin(meses)]
        df_meta_tele = df_meta_tele[df_meta_tele['data'].astype(str).isin(meses)]

    dim_rca = df_rca
    if filiais:
        dim_rca = dim_rca[dim_rca['cod_filial'].isin(filiais)]
        dim_tv = dim_tv[dim_tv['filial'].isin(filiais)]

    partes = []

    # RCAs e seus Supervisores
    kpi_rca = processar_kpis(df_fato, df_meta_rca, dim_rca, "RCA", diagnostico=False)
    if not kpi_rca.empty:
        partes.append(_acumular(kpi_rca, 'nome_entidade', 'filial_kpi', "RCA"))
        kpi_sup = pd.merge(kpi_rca, df_supervisor[['cod_supervisor', 'nm_supervisor']], on='cod_supervisor', how='left')
        kpi_sup['nm_supervisor'] = kpi_sup['nm_supervisor'].fillna('SEM SUPERVISOR')
        partes.append(_acumular(kpi_sup, 'nm_supervisor', 'filial_kpi', "Supervisor"))

    # Televendas e sua Supervisão (mesmo mapeamento usado na aba "Ranking de Supervisão")
    kpi_tv = processar_kpis(df_fato, df_meta_tele, dim_tv, "TELEVENDAS", diagnostico=False)
    if not kpi_tv.empty:
        partes.append(_acumular(kpi_tv, 'nome_entidade', 'filial_kpi', "Televendas"))
        dim_sup_tv = df_meta_tv[['cod_televenda', 'nome_supervisao']].drop_duplicates(subset='cod_televenda')
        kpi_sup_tv = pd.merge(kpi_tv, dim_sup_tv, on='cod_televenda', how='left')
        kpi_sup_tv['nome_supervisao'] = kpi_sup_tv['nome_supervisao'].fillna('SEM SUPERVISÃO')
        partes.append(_acumular(kpi_sup_tv, 'nome_supervisao', 'filial_kpi', "Supervisor Televendas"))

    colunas = ['posicao', 'filial', 'nome', 'meta', 'faturamento', 'atingimento', 'cargo']
    if not partes:
        return pd.DataFrame(columns=colunas)
    return pd.concat(partes, ignore_index=True)[colunas]


@st.cache_data(show_spinner="Gerando planilha...")
def gerar_excel_export(assinatura, filiais, meses):
    """Bytes de um .xlsx com uma aba por indicador (Faturamento Geral e
    Marcas Exclusivas). Em cache por arquivos de dados + filtros, para não
    recalcular a cada interação com o dashboard."""
    dados = carregar_dados(assinatura)
    filiais, meses = list(filiais), list(meses)

    cabecalhos = ['Posição', 'Filial', 'Nome', 'Meta', 'Faturamento', 'Atingimento', 'Cargo']
    larguras = [10, 14, 42, 18, 18, 14, 22]

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine='xlsxwriter') as writer:
        wb = writer.book
        fmt_cabecalho = wb.add_format({'bold': True, 'bg_color': '#1F2937', 'font_color': '#FFFFFF', 'border': 1})
        fmt_moeda = wb.add_format({'num_format': '"R$" #,##0.00'})
        fmt_pct = wb.add_format({'num_format': '0.0%'})
        fmt_centro = wb.add_format({'align': 'center'})

        for indicador, nome_aba in [("FATURAMENTO", "Faturamento Geral"), ("MARCAS", "Marcas Exclusivas")]:
            df = _montar_tabela_export(indicador, dados, filiais, meses)
            df.columns = cabecalhos
            df.to_excel(writer, sheet_name=nome_aba, index=False)

            ws = writer.sheets[nome_aba]
            for i, (titulo, largura) in enumerate(zip(cabecalhos, larguras)):
                ws.write(0, i, titulo, fmt_cabecalho)
                formato = {'Meta': fmt_moeda, 'Faturamento': fmt_moeda, 'Atingimento': fmt_pct,
                           'Posição': fmt_centro, 'Filial': fmt_centro}.get(titulo)
                ws.set_column(i, i, largura, formato)
            ws.freeze_panes(1, 0)
            ws.autofilter(0, 0, max(len(df), 1), len(cabecalhos) - 1)

    return buffer.getvalue()

# ==========================================
# 3. Motores de Renderização HTML/CSS
# ==========================================
def formata_br(valor):
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

def obter_cores_kpi(ating):
    if ating >= 1: return "var(--neon-green)", "text-success", "🟩"
    elif ating >= 0.8: return "var(--neon-blue)", "text-warning", "🟦"
    else: return "var(--neon-pink)", "text-danger", "🟪"

def gerar_html_resumo(df_acumulado, rotulo_entidade="RCA"):
    css = """
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
        :root { --bg-card: #161925; --text-main: #f8fafc; --text-muted: #94a3b8; --neon-green: #34d399; --neon-blue: #60a5fa; --neon-pink: #f472b6; }
        body { font-family: 'Inter', system-ui, sans-serif; margin: 0; padding: 10px; background: transparent; }
        .kpi-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 20px; width: 100%; }
        .kpi-card { background-color: var(--bg-card); border-radius: 12px; padding: 24px; border: 1px solid rgba(255, 255, 255, 0.05); display: flex; flex-direction: column; align-items: center; text-align: center; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.4); transition: transform 0.2s; }
        .kpi-card:hover { transform: translateY(-4px); border-color: rgba(255,255,255,0.15); }
        .kpi-title { color: var(--text-main); font-size: 15px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 16px; }
        .kpi-value { color: var(--text-main); font-size: 36px; font-weight: 800; margin-bottom: 4px; }
        .kpi-sub { color: var(--text-muted); font-size: 13px; font-weight: 500; margin-bottom: 4px; }
        .divider { width: 100%; border-top: 1px solid rgba(255,255,255,0.08); margin: 16px 0; }
        .text-success { color: var(--neon-green); } .text-warning { color: var(--neon-blue); } .text-danger { color: var(--neon-pink); }
        .card-destaque { background: linear-gradient(135deg, rgba(52,211,153,0.16), rgba(22,25,37,1) 65%); border: 1px solid rgba(52,211,153,0.4); border-radius: 16px; padding: 24px 28px; display: flex; align-items: center; gap: 24px; width: 100%; box-sizing: border-box; margin-bottom: 20px; box-shadow: 0 4px 20px -6px rgba(52,211,153,0.3); flex-wrap: wrap; }
        .destaque-icone { font-size: 44px; line-height: 1; }
        .destaque-valor { color: var(--neon-green); font-size: 42px; font-weight: 800; line-height: 1; }
        .destaque-label { color: var(--text-main); font-size: 14px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; margin-top: 6px; }
        .destaque-sub { margin-left: auto; color: var(--text-muted); font-size: 13px; font-weight: 600; text-align: right; }
    </style>
    """

    # Totalizador: quantidade de entidades (RCA/Televendas) que bateram >= 100%
    # da meta no período filtrado, somando todas as filiais -- indica quem
    # está indo para a convenção.
    total_geral = len(df_acumulado)
    total_indo_convencao = len(df_acumulado[df_acumulado['atingimento'] >= 1.0])

    html = f"""{css}
    <div class='card-destaque'>
        <div class='destaque-icone'>🏆</div>
        <div>
            <div class='destaque-valor'>{total_indo_convencao}</div>
            <div class='destaque-label'>{rotulo_entidade} indo para a Convenção</div>
        </div>
        <div class='destaque-sub'>{total_indo_convencao} de {total_geral} atingiram &ge; 100% da meta</div>
    </div>
    <div class='kpi-grid'>"""

    # 1. Pré-Agregação de Métricas por Filial
    lista_filiais = []
    for filial, group in df_acumulado.groupby('filial_kpi'):
        try: num_filial = int(float(filial))
        except ValueError: num_filial = str(filial).replace('.0', '')
            
        total_entidades = len(group)
        na_meta = len(group[group['atingimento'] >= 1.0])
        pct_na_meta = (na_meta / total_entidades) if total_entidades > 0 else 0
        
        meta_global = group['meta_total'].sum()
        fat_global = group['fat_total'].sum()
        ating_global = fat_global / meta_global if meta_global > 0 else 0
        
        lista_filiais.append({
            'num_filial': num_filial,
            'total_entidades': total_entidades,
            'na_meta': na_meta,
            'pct_na_meta': pct_na_meta,
            'meta_global': meta_global,
            'fat_global': fat_global,
            'ating_global': ating_global
        })
        
    # 2. Conversão e Ordenação (Ranking por Volume de Entidades na Meta)
    df_resumo = pd.DataFrame(lista_filiais)
    if not df_resumo.empty:
        df_resumo = df_resumo.sort_values(by=['pct_na_meta', 'ating_global'], ascending=[False, False])
        
    # 3. Motor de Renderização HTML
    for _, row in df_resumo.iterrows():
        _, text_class, icone = obter_cores_kpi(row['ating_global'])
        
        # Sanitização forçada: corta os dois últimos caracteres se terminar em '.0'
        filial_str = str(row['num_filial'])
        if filial_str.endswith('.0'):
            filial_str = filial_str[:-2]

        na_meta_str = str(row['na_meta'])
        if na_meta_str.endswith('.0'):
            na_meta_str = na_meta_str[:-2]

        total_entidades_str = str(row['total_entidades'])
        if total_entidades_str.endswith('.0'):
            total_entidades_str = total_entidades_str[:-2]
            
        html += f"""
        <div class='kpi-card'>
            <div class='kpi-title'>🏢 Filial {filial_str}</div>
            <div class='kpi-value'>{row['pct_na_meta']:.0%}</div>
            <div class='kpi-sub'><strong>{na_meta_str}</strong> de {total_entidades_str} atingiram >= 100%</div>
            <div class='divider'></div>
            <div class='kpi-sub' style='margin-bottom: 8px;'>Desempenho Financeiro</div>
            <div class='kpi-value {text_class}' style='font-size: 22px; margin-bottom: 8px;'>{icone} {row['ating_global']:.0%}</div>
            <div class='kpi-sub'>Meta: <strong>R$ {formata_br(row['meta_global'])}</strong></div>
            <div class='kpi-sub'>Real: <strong>R$ {formata_br(row['fat_global'])}</strong></div>
        </div>
        """
    html += "</div>"
    return html

def gerar_html_matriz(df):
    css = """
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
        :root { --bg-card: #161925; --bg-track: #0d0f16; --text-main: #f8fafc; --text-muted: #94a3b8; --neon-green: linear-gradient(90deg, #10b981, #34d399); --neon-blue: linear-gradient(90deg, #2563eb, #60a5fa); --neon-pink: linear-gradient(90deg, #e11d48, #f472b6); }
        body { font-family: 'Inter', system-ui, sans-serif; margin: 0; padding: 10px; background: transparent; }
        .dashboard-container { display: flex; flex-direction: column; gap: 24px; width: 100%; }
        .rca-card { background-color: var(--bg-card); border-radius: 12px; padding: 24px; border: 1px solid rgba(255, 255, 255, 0.05); }
        .rca-title { color: var(--text-main); font-size: 16px; font-weight: 700; margin-bottom: 24px; }
        .mes-row { margin-bottom: 20px; } .mes-row:last-child { margin-bottom: 0; }
        .mes-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
        .mes-name { font-size: 13px; font-weight: 600; display: flex; align-items: center; gap: 8px; }
        .text-success { color: #34d399; } .text-warning { color: #60a5fa; } .text-danger { color: #f472b6; }
        .mes-stats { color: var(--text-muted); font-size: 12px; font-weight: 500; }
        .highlight-val { color: var(--text-main); font-weight: 600; }
        .barra-bg { width: 100%; height: 8px; background-color: var(--bg-track); border-radius: 8px; overflow: hidden; }
        .barra-fill { height: 100%; border-radius: 8px; animation: slideIn 1.5s cubic-bezier(0.16, 1, 0.3, 1) forwards; }
        @keyframes slideIn { from { width: 0%; } to { width: var(--alvo); } }
    </style>
    """
    html = f"{css}<div class='dashboard-container'>"
    for entidade, group in df.groupby('nome_entidade'):
        html += f"<div class='rca-card'><div class='rca-title'>{entidade}</div>"
        for _, row in group.iterrows():
            mes_str = str(row['data'])
            meta, fat, ating = row['valor_meta'], row['valor_realizado'], row['atingimento']
            largura = min(ating * 100, 100)
            gradiente, text_class, icone = obter_cores_kpi(ating)
            
            html += f"""
            <div class='mes-row'>
                <div class='mes-header'>
                    <div class='mes-name {text_class}'>{icone} {mes_str}</div>
                    <div class='mes-stats'>
                        Meta: <span class='highlight-val'>R$ {formata_br(meta)}</span> &nbsp;|&nbsp; 
                        Faturado: <span class='highlight-val'>R$ {formata_br(fat)}</span> &nbsp;|&nbsp; 
                        <span class='{text_class}'>{ating:.0%}</span>
                    </div>
                </div>
                <div class='barra-bg'><div class='barra-fill' style='background: {gradiente}; --alvo: {largura:.1f}%;'></div></div>
            </div>
            """
        html += "</div>"
    html += "</div>"
    return html

def gerar_html_ranking(df):
    css = """
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
        :root { --bg-card: #161925; --bg-track: #0d0f16; --text-main: #f8fafc; --text-muted: #94a3b8; --neon-green: linear-gradient(90deg, #10b981, #34d399); --neon-blue: linear-gradient(90deg, #2563eb, #60a5fa); --neon-pink: linear-gradient(90deg, #e11d48, #f472b6); }
        body { font-family: 'Inter', system-ui, sans-serif; margin: 0; padding: 10px; background: transparent; }
        .ranking-container { display: flex; flex-direction: column; gap: 12px; width: 100%; }
        .rank-card { display: flex; align-items: center; background-color: var(--bg-card); border-radius: 12px; padding: 16px 20px; border: 1px solid rgba(255, 255, 255, 0.05); transition: transform 0.2s; }
        .rank-card:hover { transform: translateX(5px); border-color: rgba(255,255,255,0.15); }
        .rank-pos { font-size: 24px; font-weight: 700; width: 60px; text-align: center; color: var(--text-main); }
        .rank-info { flex: 1; display: flex; flex-direction: column; gap: 6px; margin-left: 12px; }
        .rank-name { font-size: 15px; font-weight: 700; color: var(--text-main); }
        .rank-stats { font-size: 12px; font-weight: 500; color: var(--text-muted); }
        .rank-stats span { color: var(--text-main); font-weight: 600; }
        .text-success { color: #34d399; } .text-warning { color: #60a5fa; } .text-danger { color: #f472b6; }
        .barra-bg { width: 100%; height: 6px; background-color: var(--bg-track); border-radius: 8px; overflow: hidden; margin-top: 2px; }
        .barra-fill { height: 100%; border-radius: 8px; animation: slideIn 1.5s cubic-bezier(0.16, 1, 0.3, 1) forwards; }
        .rank-pct { font-size: 18px; font-weight: 700; width: 100px; text-align: right; }
        @keyframes slideIn { from { width: 0%; } to { width: var(--alvo); } }
    </style>
    """
    html = f"{css}<div class='ranking-container'>"
    
    for idx, row in df.iterrows():
        entidade, meta, fat, ating = row['nome_entidade'], row['meta_total'], row['fat_total'], row['atingimento']
        # Usa a posição real (calculada antes de qualquer reordenação para exibição),
        # para que o número/medalha continue vinculado ao desempenho verdadeiro
        # mesmo quando a lista é exibida do menor para o maior.
        rank = row['posicao'] if 'posicao' in df.columns else idx + 1
        
        if rank == 1: pos_visual = "🥇"
        elif rank == 2: pos_visual = "🥈"
        elif rank == 3: pos_visual = "🥉"
        else: pos_visual = f"{rank}º"

        largura = min(ating * 100, 100)
        gradiente, text_class, _ = obter_cores_kpi(ating)
        
        html += f"""
        <div class='rank-card'>
            <div class='rank-pos'>{pos_visual}</div>
            <div class='rank-info'>
                <div class='rank-name'>{entidade}</div>
                <div class='rank-stats'>Meta: <span>R$ {formata_br(meta)}</span> &nbsp;|&nbsp; Faturado: <span>R$ {formata_br(fat)}</span></div>
                <div class='barra-bg'><div class='barra-fill' style='background: {gradiente}; --alvo: {largura:.1f}%;'></div></div>
            </div>
            <div class='rank-pct {text_class}'>{ating:.0%}</div>
        </div>
        """
    html += "</div>"
    return html

# ==========================================
# 4. Orquestração da Aplicação (UI/UX)
# ==========================================
def _definir_estado(chave, valor):
    """Callback de clique dos botões de alternância (indicador/visão/ordem).

    Usar `on_click` em vez de `if st.button(...): st.session_state.x = ...; st.rerun()`
    evita dois problemas do `st.rerun()` explícito: (1) ele corrompe o valor de
    widgets declarados mais adiante no script (ex.: os multiselects de filtro
    perdiam a seleção ao trocar de visão), e (2) o próprio botão clicado só
    aparecia destacado (type="primary") um clique depois. Um callback roda
    antes do rerun natural do clique, então o session_state já está atualizado
    quando o script é reexecutado -- sem precisar de rerun manual.
    """
    st.session_state[chave] = valor


def main():
    if 'visao_ativa' not in st.session_state:
        st.session_state.visao_ativa = "RCA"
    if 'indicador_ativo' not in st.session_state:
        st.session_state.indicador_ativo = "FATURAMENTO"
    if 'ranking_ordem' not in st.session_state:
        st.session_state.ranking_ordem = "DESC"

    st.title("Dashboard Analítico: Acompanhamento de Metas")
    
    df_fat, df_meta, df_rca, df_filial, df_supervisor, df_meta_tv, df_televendas, df_marcas_meta, df_marcas_realizado, df_marcas_meta_tv = carregar_dados(_assinatura_arquivos_dados())
    
    # ------------------ TOP BAR: SELEÇÃO DE INDICADOR ------------------
    st.markdown("### 🎯 Seleção de Indicador")
    col_ind1, col_ind2, _ = st.columns([1, 1, 4])
    
    with col_ind1:
        st.button("💰 Faturamento Geral", use_container_width=True, type="primary" if st.session_state.indicador_ativo == "FATURAMENTO" else "secondary",
                   on_click=_definir_estado, args=("indicador_ativo", "FATURAMENTO"))
    with col_ind2:
        st.button("🏷️ Marcas Exclusivas", use_container_width=True, type="primary" if st.session_state.indicador_ativo == "MARCAS" else "secondary",
                   on_click=_definir_estado, args=("indicador_ativo", "MARCAS"))

    # ------------------ TOP BAR: SELEÇÃO DE VISÃO ------------------
    st.markdown("### 📊 Visão Hierárquica")
    col_btn1, col_btn2, _ = st.columns([1, 1, 4])

    with col_btn1:
        st.button("💼 Visão RCA", use_container_width=True, type="primary" if st.session_state.visao_ativa == "RCA" else "secondary",
                   on_click=_definir_estado, args=("visao_ativa", "RCA"))

    with col_btn2:
        st.button("🎧 Visão Televendas", use_container_width=True, type="primary" if st.session_state.visao_ativa == "TELEVENDAS" else "secondary",
                   on_click=_definir_estado, args=("visao_ativa", "TELEVENDAS"))

    st.markdown("---")
    
    visao = st.session_state.visao_ativa
    indicador = st.session_state.indicador_ativo
    
    if indicador == "FATURAMENTO":
        df_fato_ativo = df_fat
        df_meta_base = df_meta if visao == "RCA" else df_meta_tv
    else:
        df_fato_ativo = df_marcas_realizado
        df_meta_base = df_marcas_meta if visao == "RCA" else df_marcas_meta_tv
    
    # ------------------ FILTROS GLOBAIS ------------------
    st.markdown("### 🔍 Filtros Analíticos")
    
    lista_filiais = sorted(df_filial['codfilial'].dropna().astype(int).unique().tolist())
    lista_meses = sorted(list(set(df_meta_base['data'].astype(str).unique()) | set(df_fato_ativo['data'].astype(str).unique())))

    if visao == "RCA":
        col_f1, col_f2, col_f3, col_f4 = st.columns(4)
        with col_f1: filiais_selecionadas = st.multiselect("📌 Filial (Código)", lista_filiais, key="filtro_filial")
        with col_f2: meses_selecionados = st.multiselect("📅 Mês", lista_meses, key="filtro_mes")
        with col_f3: sups_selecionados = st.multiselect("👥 Supervisor", sorted(df_supervisor['nm_supervisor'].dropna().unique().tolist()), key="filtro_supervisor")
        with col_f4: rcas_selecionados = st.multiselect("💼 RCA", sorted(df_rca['nm_rca'].dropna().unique().tolist()), key="filtro_rca")

        df_dim_filtrada = df_rca.copy()

        if filiais_selecionadas: df_dim_filtrada = df_dim_filtrada[df_dim_filtrada['cod_filial'].isin(filiais_selecionadas)]
        if sups_selecionados: df_dim_filtrada = df_dim_filtrada[df_dim_filtrada['cod_supervisor'].isin(df_supervisor[df_supervisor['nm_supervisor'].isin(sups_selecionados)]['cod_supervisor'].tolist())]
        if rcas_selecionados: df_dim_filtrada = df_dim_filtrada[df_dim_filtrada['nm_rca'].isin(rcas_selecionados)]
        df_meta_atual = df_meta_base.copy()

    else:
        col_f1, col_f2, col_f3 = st.columns(3)
        with col_f1: filiais_selecionadas = st.multiselect("📌 Filial (Código)", lista_filiais, key="filtro_filial")
        with col_f2: meses_selecionados = st.multiselect("📅 Mês", lista_meses, key="filtro_mes")
        with col_f3: tvs_selecionados = st.multiselect("🎧 Operador de Televendas", sorted(df_televendas['nm_televenda'].dropna().unique().tolist()), key="filtro_operador_televendas")
            
        df_dim_filtrada = preparar_dim_televendas(df_televendas, df_meta_base)

        if filiais_selecionadas: df_dim_filtrada = df_dim_filtrada[df_dim_filtrada['filial'].isin(filiais_selecionadas)]
        if tvs_selecionados: df_dim_filtrada = df_dim_filtrada[df_dim_filtrada['nm_televenda'].isin(tvs_selecionados)]
        df_meta_atual = df_meta_base.copy()

    df_fato_filtrado = df_fato_ativo.copy()
    if meses_selecionados:
        df_fato_filtrado = df_fato_filtrado[df_fato_filtrado['data'].astype(str).isin(meses_selecionados)]
        df_meta_atual = df_meta_atual[df_meta_atual['data'].astype(str).isin(meses_selecionados)]

    # ------------------ EXPORTAÇÃO EXCEL ------------------
    col_exp, col_exp_info = st.columns([1, 3])
    with col_exp:
        st.download_button(
            "📥 Baixar planilha Excel",
            data=gerar_excel_export(_assinatura_arquivos_dados(), tuple(filiais_selecionadas), tuple(meses_selecionados)),
            file_name="ranking_metas.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    with col_exp_info:
        st.caption("Abas **Faturamento Geral** e **Marcas Exclusivas**, com RCAs, Televendas e Supervisores. "
                   "Considera os filtros de Filial e Mês selecionados.")

    st.markdown("---")

    # ------------------ COMPUTAÇÃO & NAVEGAÇÃO ------------------
    with st.spinner(f"Processando modelo de {indicador} para a visão {visao}..."):
        df_kpi = processar_kpis(df_fato_filtrado, df_meta_atual, df_dim_filtrada, visao)
    
    if df_kpi.empty:
        st.warning("⚠️ Nenhum dado encontrado para os filtros selecionados ou nenhuma meta cadastrada neste contexto.")
    else:
        # Acumulado padrão por Entidade (RCA ou Operador)
        df_acumulado = df_kpi.groupby(['nome_entidade', 'filial_kpi']).agg(
            meta_total=('valor_meta', 'sum'),
            fat_total=('valor_realizado', 'sum')
        ).reset_index()
        
        df_acumulado['atingimento'] = df_acumulado.apply(
            lambda row: row['fat_total'] / row['meta_total'] if row['meta_total'] > 0 else 0, axis=1
        )
        df_acumulado = df_acumulado.sort_values(by='atingimento', ascending=False).reset_index(drop=True)
        df_acumulado['posicao'] = df_acumulado.index + 1

        # Geração Dinâmica das Abas (Supervisor só aparece na visão RCA)
        if visao == "RCA":
            # 1. Traz o nome do supervisor para a tabela base cruzando com a dim_supervisor
            df_kpi_sup = pd.merge(df_kpi, df_supervisor[['cod_supervisor', 'nm_supervisor']], on='cod_supervisor', how='left')
            df_kpi_sup['nm_supervisor'] = df_kpi_sup['nm_supervisor'].fillna('SEM SUPERVISOR')
            
            # 2. Agrupa a performance inteira na figura do Supervisor
            df_sup = df_kpi_sup.groupby('nm_supervisor').agg(
                meta_total=('valor_meta', 'sum'),
                fat_total=('valor_realizado', 'sum')
            ).reset_index()
            
            df_sup['atingimento'] = df_sup.apply(
                lambda row: row['fat_total'] / row['meta_total'] if row['meta_total'] > 0 else 0, axis=1
            )
            df_sup = df_sup.sort_values(by='atingimento', ascending=False).reset_index(drop=True)
            
            # Renomeia para 'nome_entidade' para reutilizar o motor de HTML já existente
            df_sup.rename(columns={'nm_supervisor': 'nome_entidade'}, inplace=True)
            
            # Montagem das 4 Abas
            tab_resumo, tab_mensal, tab_ranking, tab_ranking_sup = st.tabs([
                "📈 Resumo Executivo (Filiais)", 
                "📅 Visão Mensal (Evolução)", 
                "🏆 Ranking Acumulado (RCA)",
                "👥 Ranking de Supervisores"
            ])
            
            with tab_ranking_sup:
                html_ranking_sup = gerar_html_ranking(df_sup)
                components.html(html_ranking_sup, height=950, scrolling=True)
                
        else:
            # 1. Mapeia cod_televenda -> nome_supervisao a partir da própria planilha
            #    de metas de televendas (coluna adicionada nela), já que não existe
            #    uma dimensão de supervisão separada para essa visão.
            dim_sup_televendas = df_meta_tv[['cod_televenda', 'nome_supervisao']].drop_duplicates(subset='cod_televenda')

            # 2. Traz o nome da supervisão para a tabela base cruzando pelo código do operador
            df_kpi_sup_tv = pd.merge(df_kpi, dim_sup_televendas, on='cod_televenda', how='left')
            df_kpi_sup_tv['nome_supervisao'] = df_kpi_sup_tv['nome_supervisao'].fillna('SEM SUPERVISÃO')

            # 3. Agrupa a performance inteira na figura da Supervisão
            df_sup_tv = df_kpi_sup_tv.groupby('nome_supervisao').agg(
                meta_total=('valor_meta', 'sum'),
                fat_total=('valor_realizado', 'sum')
            ).reset_index()

            df_sup_tv['atingimento'] = df_sup_tv.apply(
                lambda row: row['fat_total'] / row['meta_total'] if row['meta_total'] > 0 else 0, axis=1
            )
            df_sup_tv = df_sup_tv.sort_values(by='atingimento', ascending=False).reset_index(drop=True)

            # Renomeia para 'nome_entidade' para reutilizar o motor de HTML já existente
            df_sup_tv.rename(columns={'nome_supervisao': 'nome_entidade'}, inplace=True)

            # Visão Televendas: agora com 4 Abas (Supervisão incluída)
            tab_resumo, tab_mensal, tab_ranking, tab_ranking_sup = st.tabs([
                "📈 Resumo Executivo (Filiais)",
                "📅 Visão Mensal (Evolução)",
                "🏆 Ranking Acumulado",
                "👥 Ranking de Supervisão"
            ])

            with tab_ranking_sup:
                html_ranking_sup = gerar_html_ranking(df_sup_tv)
                components.html(html_ranking_sup, height=950, scrolling=True)
        
        # Renderização das Abas Compartilhadas
        with tab_resumo:
            rotulo_entidade = "RCAs" if visao == "RCA" else "Televendas"
            html_resumo = gerar_html_resumo(df_acumulado, rotulo_entidade)
            components.html(html_resumo, height=880, scrolling=True)

        with tab_mensal:
            html_mensal = gerar_html_matriz(df_kpi)
            components.html(html_mensal, height=700, scrolling=True)
            
        with tab_ranking:
            col_ord1, col_ord2, _ = st.columns([1, 1, 4])
            with col_ord1:
                st.button("🔽 Maior para Menor", use_container_width=True, type="primary" if st.session_state.ranking_ordem == "DESC" else "secondary",
                          on_click=_definir_estado, args=("ranking_ordem", "DESC"))
            with col_ord2:
                st.button("🔼 Menor para Maior", use_container_width=True, type="primary" if st.session_state.ranking_ordem == "ASC" else "secondary",
                          on_click=_definir_estado, args=("ranking_ordem", "ASC"))

            df_ranking = df_acumulado.sort_values(by='atingimento', ascending=(st.session_state.ranking_ordem == "ASC")).reset_index(drop=True)
            html_ranking = gerar_html_ranking(df_ranking)
            components.html(html_ranking, height=950, scrolling=True)

if __name__ == "__main__":
    main()
