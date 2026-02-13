import os
import json
import glob
import pandas as pd
import numpy as np
import re

# ==============================================================================
# CONFIGURAÇÕES DE CAMINHOS
# ==============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
PROCESSED_DIR = os.path.join(DATA_DIR, 'processed')
GT_DIR = os.path.join(DATA_DIR, 'ground_truth', 'final') 
OUTPUT_DIR = os.path.join(DATA_DIR, 'variability_tables_f1')

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ==============================================================================
# 1. CARREGAMENTO DO GROUND TRUTH (FORMATO MATRIZ 0/1)
# ==============================================================================
def carregar_ground_truth():
    print("🔍 Carregando Gabaritos (Ground Truth) - Modo Matriz...")
    gt_data = {} 
    
    csv_files = glob.glob(os.path.join(GT_DIR, "GT_Grupo_*.csv"))
    
    if not csv_files:
        print(f"❌ ERRO: Nenhum CSV encontrado em {GT_DIR}")
        return None

    for csv_file in csv_files:
        try:
            # Extrai o número do grupo (GT_Grupo_3.csv -> '3')
            match = re.search(r'GT_Grupo_(\d+)', os.path.basename(csv_file))
            if not match: continue
            
            group_num = match.group(1)
            
            # Lê o CSV
            df = pd.read_csv(csv_file)
            
            # Normaliza colunas (lowercase)
            df.columns = [c.lower().strip() for c in df.columns]
            
            # Identifica a coluna ID
            col_id = next((c for c in df.columns if c == 'id'), None)
            
            if not col_id:
                print(f"⚠️ Coluna ID não encontrada em {os.path.basename(csv_file)}")
                continue

            # Identifica colunas de defeito (Tudo que NÃO é ID e NÃO é User Story)
            cols_ignoradas = ['id', 'user story', 'user_story', 'story', 'text', 'desc']
            cols_defeito = [c for c in df.columns if c not in cols_ignoradas]

            gt_data[group_num] = {}

            for _, row in df.iterrows():
                try:
                    sid = int(row[col_id])
                    
                    if sid not in gt_data[group_num]: 
                        gt_data[group_num][sid] = set()
                    
                    # Itera sobre as colunas (atomic.conjunctions, etc.)
                    for defeito_col in cols_defeito:
                        # Se o valor for 1, o defeito existe
                        valor = row[defeito_col]
                        if valor == 1 or str(valor).strip() == '1':
                            # Adiciona o NOME DA COLUNA como o tipo de defeito
                            gt_data[group_num][sid].add(defeito_col)
                            
                except Exception as ex_row:
                    continue
                    
        except Exception as e:
            print(f"❌ Erro ao ler GT {csv_file}: {e}")

    print(f"✅ Gabaritos carregados para os grupos: {list(gt_data.keys())}")
    return gt_data

# ==============================================================================
# 2. FUNÇÃO DE CÁLCULO DE F1 POR HISTÓRIA
# ==============================================================================
def calcular_f1_story(pred_set, true_set):
    # Normalização extra para garantir match (ex: 'atomic.conjunctions' vs 'atomic.conjunctions')
    # O CSV tem nomes de colunas como defeitos. O JSON deve bater com isso.
    
    # Caso especial: Ambos vazios (História Correta e Modelo acertou)
    if not pred_set and not true_set:
        return 1.0
    
    if not pred_set or not true_set:
        return 0.0
        
    tp = len(pred_set.intersection(true_set))
    fp = len(pred_set - true_set)
    fn = len(true_set - pred_set)
    
    if tp == 0: return 0.0
    
    precision = tp / (tp + fp)
    recall = tp / (tp + fn)
    
    if precision + recall == 0: return 0.0
    
    return 2 * (precision * recall) / (precision + recall)

# ==============================================================================
# 3. LEITURA ROBUSTA DE JSON
# ==============================================================================
def limpar_e_ler_json(filepath):
    if os.path.getsize(filepath) == 0: return None
    
    content = None
    # Tenta ler UTF-8 primeiro, depois outros se falhar
    for enc in ['utf-8', 'utf-8-sig', 'latin-1', 'cp1252']:
        try:
            with open(filepath, 'r', encoding=enc) as f:
                content = f.read()
            break
        except: continue
        
    if not content: return None

    # Limpeza de Markdown
    content = content.strip()
    if "```" in content:
        content = re.sub(r'^```[a-zA-Z]*\s*', '', content)
        content = re.sub(r'\s*```$', '', content)

    try:
        # Busca JSON entre { }
        start = content.find('{')
        end = content.rfind('}')
        if start != -1 and end != -1:
            data = json.loads(content[start:end+1])
            return data
    except: pass
    return None

# ==============================================================================
# 4. PROCESSAMENTO PRINCIPAL
# ==============================================================================
def processar_f1_variabilidade(gt_data):
    aggregated_data = {} 
    
    techniques = ['zero-shot', 'one-shot', 'few-shot']
    
    for tech in techniques:
        tech_path = os.path.join(PROCESSED_DIR, tech)
        if not os.path.exists(tech_path): continue
        
        models = [d for d in os.listdir(tech_path) if os.path.isdir(os.path.join(tech_path, d))]
        
        for model in models:
            print(f"Calculando F1: {model} ({tech})...")
            model_path = os.path.join(tech_path, model)
            projects = [d for d in os.listdir(model_path) if os.path.isdir(os.path.join(model_path, d))]
            
            f1_scores_per_run_globais = [] 

            for project_folder in projects:
                match = re.search(r'g(\d+)', project_folder)
                if not match: continue
                
                group_id = str(int(match.group(1)))
                
                if group_id not in gt_data: continue
                
                gt_project = gt_data[group_id]
                proj_path = os.path.join(model_path, project_folder)
                
                # Busca TXT e JSON
                exec_files = glob.glob(os.path.join(proj_path, "execution_*.txt")) + \
                             glob.glob(os.path.join(proj_path, "execution_*.json"))
                
                for exec_file in exec_files:
                    data = limpar_e_ler_json(exec_file)
                    if not data: continue
                    
                    pred_defects = {}
                    for d in data.get('defects', []):
                        sid = d.get('story_id')
                        # Importante: O nome do defeito deve bater com a coluna do CSV
                        dtype = str(d.get('defect_type', '')).strip().lower()
                        if sid:
                            if sid not in pred_defects: pred_defects[sid] = set()
                            pred_defects[sid].add(dtype)
                    
                    # Calcula F1 Médio desta Run
                    all_story_ids = set(gt_project.keys()) | set(pred_defects.keys())
                    
                    f1_list_run = []
                    for sid in all_story_ids:
                        f1 = calcular_f1_story(pred_defects.get(sid, set()), gt_project.get(sid, set()))
                        f1_list_run.append(f1)
                    
                    if f1_list_run:
                        f1_scores_per_run_globais.append(np.mean(f1_list_run))

            if f1_scores_per_run_globais:
                aggregated_data[(model, tech)] = f1_scores_per_run_globais

    return aggregated_data

# ==============================================================================
# 5. GERAR TABELA
# ==============================================================================
def gerar_tabela_final(aggregated_data):
    if not aggregated_data:
        print("❌ Nenhum dado calculado.")
        return

    rows = []
    for (model, tech), f1_values in aggregated_data.items():
        media = np.mean(f1_values)
        dp = np.std(f1_values)
        cv = (dp / media * 100) if media > 0 else 0.0
        
        rows.append({
            'Modelo': model,
            'Tecnica': tech,
            'Média (F1)': media,
            'DP (F1)': dp,
            'CV (%)': cv
        })
    
    df = pd.DataFrame(rows)
    
    try:
        df_pivot = df.pivot(index='Modelo', columns='Tecnica', values=['Média (F1)', 'DP (F1)', 'CV (%)'])
        df_pivot = df_pivot.swaplevel(0, 1, axis=1).sort_index(axis=1)
        
        desired_order = []
        for t in ['zero-shot', 'one-shot', 'few-shot']:
            desired_order.append((t, 'Média (F1)'))
            desired_order.append((t, 'DP (F1)'))
            desired_order.append((t, 'CV (%)'))
            
        final_cols = [c for c in desired_order if c in df_pivot.columns]
        df_final = df_pivot[final_cols]
        
        outfile = os.path.join(OUTPUT_DIR, "Tabela_Variabilidade_F1_Matriz.xlsx")
        df_final.to_excel(outfile)
        print(f"\n✅ SUCESSO! Tabela F1 (Matriz) gerada em:\n   {outfile}")
        
    except Exception as e:
        print(f"Erro salvando tabela: {e}")
        df.to_csv(os.path.join(OUTPUT_DIR, "backup_dados_f1.csv"), index=False)

if __name__ == "__main__":
    gt = carregar_ground_truth()
    if gt:
        data = processar_f1_variabilidade(gt)
        gerar_tabela_final(data)