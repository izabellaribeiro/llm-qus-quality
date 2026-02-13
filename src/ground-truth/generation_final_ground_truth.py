import pandas as pd
import os
import glob
import re
import numpy as np
from pathlib import Path

# --- 1. CONFIGURAÇÃO INTELIGENTE DE CAMINHOS ---

SCRIPT_PATH = Path(__file__).resolve()
# Volta 3 níveis (src/ground-truth -> src -> raiz)
PROJECT_ROOT = SCRIPT_PATH.parent.parent.parent
BASE_DATA_DIR = PROJECT_ROOT / "data" / "ground_truth"

DIR_ESP1 = BASE_DATA_DIR / "esp1"
DIR_ESP2 = BASE_DATA_DIR / "esp2"
FILE_CONSENSO = BASE_DATA_DIR / "conflicts" / "relatorio_conflitos_final.xlsx"
DIR_OUTPUT = BASE_DATA_DIR / "final"

# Verifica caminhos críticos
if not BASE_DATA_DIR.exists():
    print(f"❌ ERRO CRÍTICO: Pasta de dados não encontrada em: {BASE_DATA_DIR}")
    # Fallback para debug
    print(f"   (Caminho do script: {SCRIPT_PATH})")
    exit()

os.makedirs(DIR_OUTPUT, exist_ok=True)

# ---------------------------------------------------

CRITERIOS_QUS = [
    "well_formed.no_role", 
    "well_formed.no_means", 
    "atomic.conjunctions", 
    "minimal.punctuation", 
    "minimal.brackets", 
    "minimal.indicator_repetition",
    "unique.identical", 
    "uniform.uniform"
]

def normalize_text(text):
    if not isinstance(text, str): return str(text)
    return " ".join(text.split()).lower().strip()

def extract_group_id(filename):
    match = re.search(r'(?:group|grupo|g)\s*[-_]?\s*(\d+)', str(filename).lower())
    if match: return match.group(1)
    return None

def find_pair_file(filename_esp1, dir_esp2):
    group_id = extract_group_id(filename_esp1)
    if not group_id: return None
    for c in glob.glob(os.path.join(str(dir_esp2), "*.csv")):
        if extract_group_id(os.path.basename(c)) == group_id:
            return c
    return None

def get_col_name(df, target):
    if target in df.columns: return target
    for col in df.columns:
        if target.lower() == col.lower().strip(): return col
    for col in df.columns:
        if target in col: return col
    return None

def get_id_column(df):
    candidates = ['id', 'story_id', 'story id', 'id_story', 'number', '#', 'no']
    for col in df.columns:
        if col.lower().strip() in candidates:
            return col
    return None

def get_story_column(df):
    candidates = [
        'user story', 'user_story', 'story', 'story text', 
        'text', 'texto', 'description', 'descrição', 'content', 'conteudo'
    ]
    for col in df.columns:
        if col.lower().strip() in candidates:
            return col
    for col in df.columns:
        if 'story' in col.lower():
            return col
    return None

def carregar_consenso():
    caminho_arquivo = str(FILE_CONSENSO)
    if not os.path.exists(caminho_arquivo):
        print(f"❌ ARQUIVO DE CONSENSO NÃO ENCONTRADO EM: {caminho_arquivo}")
        return None
    
    print(f"📖 Lendo arquivo de consenso...")
    try:
        df = pd.read_excel(caminho_arquivo)
    except Exception as e:
        print(f"❌ Erro ao ler Excel: {e}")
        return None

    df['Consenso'] = pd.to_numeric(df['Consenso'], errors='coerce')
    if 'User Story' in df.columns:
        df['text_norm'] = df['User Story'].apply(normalize_text)
    
    df['group_id'] = df['Dataset'].apply(lambda x: extract_group_id(str(x)))
    return df

def buscar_decisao(row_data, df_consenso_grupo):
    story_id = str(row_data['id'])
    story_text_norm = normalize_text(row_data['text'])
    criterio = row_data['criterio']
    val2 = row_data['val2']

    df_crit = df_consenso_grupo[df_consenso_grupo['Critério'] == criterio]
    match = pd.DataFrame()

    # Tenta match por ID
    if story_id and story_id.lower() not in ['n/a', 'nan', 'none', '', '0']:
        if 'ID' in df_crit.columns:
            match = df_crit[df_crit['ID'].astype(str).str.strip() == story_id.strip()]

    # Fallback: Tenta match por Texto Normalizado
    if match.empty:
        match = df_crit[df_crit['text_norm'] == story_text_norm]

    if not match.empty:
        decisao = match.iloc[0]['Consenso']
        if pd.notna(decisao):
            return int(decisao)
        return int(val2)
    
    return int(val2)

def processar_ground_truths():
    df_consenso_full = carregar_consenso()
    if df_consenso_full is None: return

    files_esp1 = glob.glob(os.path.join(str(DIR_ESP1), "*.csv"))
    print(f"🔍 Arquivos encontrados em ESP1: {len(files_esp1)}")
    
    if len(files_esp1) == 0:
        print(f"⚠️ A pasta ESP1 parece vazia ou caminho errado: {DIR_ESP1}")
        return

    print(f"\n🚀 Iniciando processamento para: {DIR_OUTPUT}\n")

    for file1 in files_esp1:
        filename1 = os.path.basename(file1)
        file2 = find_pair_file(filename1, DIR_ESP2)
        group_id = extract_group_id(filename1)
        
        if not file2: 
            print(f"⚠️ Pulei Grupo {group_id}: Par não encontrado.")
            continue
        
        print(f"⚙️ Processando Grupo {group_id}...")

        # --- CORREÇÃO PRINCIPAL AQUI: header=0 ---
        try:
            # header=0 diz que a primeira linha contém os nomes das colunas
            df1 = pd.read_csv(file1, sep=None, engine='python', header=0, encoding='utf-8')
            df2 = pd.read_csv(file2, sep=None, engine='python', header=0, encoding='utf-8')
        except:
            # Fallback para encoding latin1 se utf-8 falhar
            df1 = pd.read_csv(file1, sep=None, engine='python', header=0, encoding='latin1')
            df2 = pd.read_csv(file2, sep=None, engine='python', header=0, encoding='latin1')
        # -----------------------------------------

        col_story1 = get_story_column(df1)
        col_story2 = get_story_column(df2)

        if col_story1 is None:
            print(f"❌ ERRO: Não encontrei coluna de texto no arquivo ESP1: {filename1}")
            print(f"   Colunas detectadas: {list(df1.columns)}")
            continue
            
        if col_story2 is None:
            print(f"❌ ERRO: Não encontrei coluna de texto no arquivo ESP2 do grupo {group_id}")
            continue

        col_id1 = get_id_column(df1)
        
        df_consenso_grupo = df_consenso_full[df_consenso_full['group_id'] == group_id]
        final_rows = []

        for idx, row in df1.iterrows():
            story_text = row[col_story1]
            
            raw_id = row[col_id1] if col_id1 else None
            
            if pd.notna(raw_id) and str(raw_id).strip() not in ['', 'nan', 'N/A', 'None']:
                story_id = str(raw_id).strip()
            else:
                story_id = str(idx + 1)

            text_norm = normalize_text(story_text)
            
            row2_match = df2[df2[col_story2].apply(normalize_text) == text_norm]
            row2 = None
            if not row2_match.empty:
                row2 = row2_match.iloc[0]

            new_row = {'ID': story_id, 'User Story': story_text}

            for crit in CRITERIOS_QUS:
                col1_name = get_col_name(df1, crit)
                val1 = int(row[col1_name]) if col1_name else 0
                
                if row2 is not None:
                    col2_name = get_col_name(df2, crit)
                    val2 = int(row2[col2_name]) if col2_name else 0
                else:
                    val2 = val1 

                if val1 == val2:
                    final_val = val1
                else:
                    dados_conflito = {
                        'id': story_id,
                        'text': story_text,
                        'criterio': crit,
                        'val1': val1,
                        'val2': val2 
                    }
                    final_val = buscar_decisao(dados_conflito, df_consenso_grupo)

                new_row[crit] = final_val
            
            final_rows.append(new_row)

        if final_rows:
            df_final = pd.DataFrame(final_rows)
            cols = ['ID', 'User Story'] + CRITERIOS_QUS
            df_final = df_final[cols]
            
            output_filename = f"GT_Grupo_{group_id}.csv"
            output_path = DIR_OUTPUT / output_filename
            df_final.to_csv(output_path, index=False)
            print(f"  ✅ Salvo: {output_filename}")

if __name__ == "__main__":
    processar_ground_truths()