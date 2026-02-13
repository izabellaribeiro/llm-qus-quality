import os
import glob
import pandas as pd
import numpy as np
import re
from sklearn.metrics import precision_score, recall_score, f1_score, matthews_corrcoef

# ==============================================================================
# CONFIGURAÇÕES
# ==============================================================================
BASE_DIR = "data"
# Caminho dos Gabaritos
GT_DIR = os.path.join(BASE_DIR, "ground_truth/final")
# Caminho dos Arquivos Processados do AQUSA (Sugestão do usuário)
AQUSA_PROCESSED_DIR = os.path.join(BASE_DIR, "processed_normalized/baseline_aqusa")
# Arquivo de Saída
OUTPUT_FILE = os.path.join(BASE_DIR, "Metricas_AQUSA_Final.xlsx")

def calculate_metrics():
    results = []
    
    # Busca arquivos CSV na pasta processada
    aqusa_files = glob.glob(os.path.join(AQUSA_PROCESSED_DIR, "*.csv"))
    
    if not aqusa_files:
        print(f"❌ Nenhum arquivo encontrado em {AQUSA_PROCESSED_DIR}")
        return

    print(f"📂 Encontrados {len(aqusa_files)} arquivos do AQUSA processados.")

    for aqusa_file in aqusa_files:
        filename = os.path.basename(aqusa_file)
        
        # 1. Identifica o Grupo (ex: g03-loudoun.csv -> 3)
        match = re.search(r'g(\d+)', filename)
        if not match:
            print(f"⚠️ Pulei {filename}: ID do grupo não identificado.")
            continue
            
        group_id = str(int(match.group(1))) # Remove zeros à esquerda ('03' -> '3')
        
        # 2. Encontra o Gabarito correspondente
        gt_file = os.path.join(GT_DIR, f"GT_Grupo_{group_id}.csv")
        
        # Tenta achar se o nome for ligeiramente diferente
        if not os.path.exists(gt_file):
            gt_files = glob.glob(os.path.join(GT_DIR, f"GT_Grupo_{group_id}.csv"))
            if gt_files: gt_file = gt_files[0]
            else:
                print(f"⚠️ Pulei {filename}: Gabarito GT_Grupo_{group_id}.csv não encontrado.")
                continue
            
        try:
            # 3. Carrega os arquivos
            df_aqusa = pd.read_csv(aqusa_file)
            df_gt = pd.read_csv(gt_file)
            
            # Normaliza nomes das colunas (lowercase e strip)
            df_aqusa.columns = [c.lower().strip() for c in df_aqusa.columns]
            df_gt.columns = [c.lower().strip() for c in df_gt.columns]
            
            # Identifica colunas de ID para alinhar as histórias
            id_col_aqusa = 'story_id' if 'story_id' in df_aqusa.columns else df_aqusa.columns[0]
            id_col_gt = 'id' if 'id' in df_gt.columns else df_gt.columns[0]
            
            # 4. Faz o Merge (Combina as tabelas pelo ID da história)
            # Isso garante que estamos comparando a história 1 com a 1, 2 com a 2, etc.
            df_merged = pd.merge(df_gt, df_aqusa, left_on=id_col_gt, right_on=id_col_aqusa, suffixes=('_gt', '_aqusa'))
            
            # 5. Define o que é "Defeito" (Classificação Binária)
            
            # Colunas que NÃO são defeitos no GT
            non_defect_cols = ['id', 'user story', 'user_story', 'story', 'text', 'desc']
            # As colunas de defeito são todas as outras
            defect_cols_gt = [c for c in df_gt.columns if c not in non_defect_cols]
            
            # --- Y_TRUE (Gabarito) ---
            # Se qualquer coluna de defeito for 1, a história é "Defeituosa"
            y_true = df_merged[[c + '_gt' for c in defect_cols_gt]].apply(lambda x: 1 if (x == 1).any() else 0, axis=1)
            
            # --- Y_PRED (AQUSA) ---
            # Verifica quais colunas do AQUSA correspondem aos nomes do GT
            defect_cols_aqusa = [c for c in df_aqusa.columns if c in defect_cols_gt]
            
            if not defect_cols_aqusa:
                # Fallback: Se não achar colunas pelo nome, usa 'defects_found' se existir
                if 'defects_found' in df_aqusa.columns:
                     y_pred = df_merged['defects_found'].apply(lambda x: 1 if x > 0 else 0)
                else:
                    print(f"⚠️ Pulei {filename}: Colunas de defeito não identificadas.")
                    continue
            else:
                 # Se achar colunas, verifica se alguma delas é 1
                 aqusa_cols_mapped = [c + '_aqusa' for c in defect_cols_aqusa]
                 y_pred = df_merged[aqusa_cols_mapped].apply(lambda x: 1 if (x == 1).any() else 0, axis=1)

            # 6. Calcula Métricas
            precision = precision_score(y_true, y_pred, zero_division=0)
            recall = recall_score(y_true, y_pred, zero_division=0)
            f1 = f1_score(y_true, y_pred, zero_division=0)
            mcc = matthews_corrcoef(y_true, y_pred)
            
            results.append({
                'Projeto': filename,
                'Grupo': group_id,
                'Precision': precision,
                'Recall': recall,
                'F1-score': f1,
                'MCC': mcc
            })
            
            print(f"✅ Processado {filename}: F1={f1:.4f} | MCC={mcc:.4f}")

        except Exception as e:
            print(f"❌ Erro ao processar {filename}: {e}")

    # Salva Resultado Final
    if results:
        df_results = pd.DataFrame(results)
        # Formatação bonita para Excel
        cols_num = ['Precision', 'Recall', 'F1-score', 'MCC']
        for c in cols_num:
            df_results[c] = df_results[c].map('{:.4f}'.format)
            
        df_results.to_excel(OUTPUT_FILE, index=False)
        print(f"\n📊 Tabela gerada com sucesso: {OUTPUT_FILE}")
        print(df_results)
    else:
        print("\nNenhum resultado gerado.")

if __name__ == "__main__":
    calculate_metrics()