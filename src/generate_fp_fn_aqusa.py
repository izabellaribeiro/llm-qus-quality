import os
import glob
import pandas as pd
import numpy as np
import re

# ==============================================================================
# CONFIGURAÇÕES
# ==============================================================================
BASE_DIR = "data"
GT_DIR = os.path.join(BASE_DIR, "ground_truth/final")
AQUSA_DIR = os.path.join(BASE_DIR, "processed_normalized/baseline_aqusa")
OUTPUT_FILE = os.path.join(BASE_DIR, "Analise_Erros_FP_FN_AQUSA.xlsx")

# TAXONOMIA (Mesma usada para os LLMs)
TAXONOMIA = {
    'Sintatico': [
        'well_formed.no_role', 'well_formed.no_means', 
        'minimal.punctuation', 'minimal.brackets'
    ],
    'Pragmatico': [
        'atomic.conjunctions', 'minimal.indicator_repetition', 
        'unique.identical', 'uniform.uniform'
    ]
}

def get_categoria(defect_type):
    if defect_type in TAXONOMIA['Sintatico']: return 'Sintatico'
    if defect_type in TAXONOMIA['Pragmatico']: return 'Pragmatico'
    return 'Outro'

# ==============================================================================
# 1. CARREGAR GABARITO (Ground Truth)
# ==============================================================================
def carregar_ground_truth():
    print("🔍 Carregando Gabaritos...")
    gt_data = {} # {group_id: set((story_id, defect_type))}
    
    csv_files = glob.glob(os.path.join(GT_DIR, "GT_Grupo_*.csv"))
    
    for csv_file in csv_files:
        try:
            match = re.search(r'GT_Grupo_(\d+)', os.path.basename(csv_file))
            if not match: continue
            group_num = str(int(match.group(1)))
            
            df = pd.read_csv(csv_file)
            df.columns = [c.lower().strip() for c in df.columns]
            
            col_id = next((c for c in df.columns if c == 'id'), None)
            
            # Identifica colunas de defeito
            cols_ignoradas = ['id', 'user story', 'user_story', 'story', 'text', 'desc']
            cols_defeito = [c for c in df.columns if c not in cols_ignoradas]

            gt_data[group_num] = set()
            for _, row in df.iterrows():
                sid = int(row[col_id])
                for col in cols_defeito:
                    if row[col] == 1 or str(row[col]).strip() == '1':
                        gt_data[group_num].add((sid, col))
        except: pass
    return gt_data

# ==============================================================================
# 2. PROCESSAR AQUSA
# ==============================================================================
def processar_aqusa(gt_data):
    aqusa_files = glob.glob(os.path.join(AQUSA_DIR, "*.csv"))
    if not aqusa_files:
        print("❌ Nenhum arquivo AQUSA encontrado.")
        return pd.DataFrame()

    print(f"📂 Processando {len(aqusa_files)} arquivos do AQUSA...")
    rows = []

    for f in aqusa_files:
        filename = os.path.basename(f)
        
        # Identifica Grupo
        match = re.search(r'g(\d+)', filename)
        if not match: continue
        group_id = str(int(match.group(1)))
        
        if group_id not in gt_data: continue
        
        # Conjuntos
        gt_set = gt_data[group_id] # Real {(sid, tipo)}
        pred_set = set()           # Predito {(sid, tipo)}
        
        # Lê AQUSA
        try:
            df = pd.read_csv(f)
            df.columns = [c.lower().strip() for c in df.columns]
            id_col = 'story_id' if 'story_id' in df.columns else df.columns[0]
            
            # Monta conjunto de predições
            for _, row in df.iterrows():
                sid = int(row[id_col])
                for col in df.columns:
                    # Se for uma coluna de defeito conhecida e tiver valor 1
                    if col in (TAXONOMIA['Sintatico'] + TAXONOMIA['Pragmatico']):
                        if row[col] == 1 or str(row[col]).strip() == '1':
                            pred_set.add((sid, col))
                            
        except Exception as e:
            print(f"Erro lendo {filename}: {e}")
            continue

        # --- CÁLCULOS ---
        
        # 1. Total Identificado (O que a ferramenta disse que achou)
        identificados_sint = 0
        identificados_prag = 0
        for _, dtype in pred_set:
            cat = get_categoria(dtype)
            if cat == 'Sintatico': identificados_sint += 1
            elif cat == 'Pragmatico': identificados_prag += 1

        # 2. Falsos Positivos (Predito - Real)
        fp_set = pred_set - gt_set
        fp_sint = 0
        fp_prag = 0
        for _, dtype in fp_set:
            cat = get_categoria(dtype)
            if cat == 'Sintatico': fp_sint += 1
            elif cat == 'Pragmatico': fp_prag += 1
            
        # 3. Falsos Negativos (Real - Predito)
        fn_set = gt_set - pred_set
        fn_sint = 0
        fn_prag = 0
        for _, dtype in fn_set:
            cat = get_categoria(dtype)
            if cat == 'Sintatico': fn_sint += 1
            elif cat == 'Pragmatico': fn_prag += 1

        rows.append({
            'Projeto': filename,
            'Grupo': group_id,
            
            # O que o AQUSA achou (Total Detectado)
            'Identificados Sintáticos': identificados_sint,
            'Identificados Pragmáticos': identificados_prag,
            'Total Identificado': identificados_sint + identificados_prag,
            
            # Erros do AQUSA (Falsos Positivos)
            'FP Sintáticos': fp_sint,
            'FP Pragmáticos': fp_prag,
            'Total FP': fp_sint + fp_prag,
            
            # Omissões do AQUSA (Falsos Negativos)
            'FN Sintáticos': fn_sint,
            'FN Pragmáticos': fn_prag,
            'Total FN': fn_sint + fn_prag
        })
        
        print(f"✅ {filename}: FP={fp_sint+fp_prag}, FN={fn_sint+fn_prag}")

    return pd.DataFrame(rows)

if __name__ == "__main__":
    gt = carregar_ground_truth()
    if gt:
        df = processar_aqusa(gt)
        if not df.empty:
            with pd.ExcelWriter(OUTPUT_FILE) as writer:
                df.to_excel(writer, sheet_name='Analise Detalhada', index=False)
            print(f"\n📊 Tabela gerada com sucesso: {OUTPUT_FILE}")
            print(df.head())
        else:
            print("Nenhum dado gerado.")