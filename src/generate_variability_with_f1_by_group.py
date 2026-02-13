import os
import json
import glob
import pandas as pd
import numpy as np
import re

# ==============================================================================
# CONFIGURAÇÕES
# ==============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
PROCESSED_DIR = os.path.join(DATA_DIR, 'processed')
GT_DIR = os.path.join(DATA_DIR, 'ground_truth', 'final') 
OUTPUT_DIR = os.path.join(DATA_DIR, 'variability_tables_detalhadas')

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ==============================================================================
# 1. CARREGAMENTO DO GROUND TRUTH (Modo Matriz)
# ==============================================================================
def carregar_ground_truth():
    print("🔍 Carregando Gabaritos...")
    gt_data = {} 
    csv_files = glob.glob(os.path.join(GT_DIR, "GT_Grupo_*.csv"))
    
    if not csv_files:
        print("❌ ERRO: Sem CSVs de gabarito.")
        return None

    for csv_file in csv_files:
        try:
            match = re.search(r'GT_Grupo_(\d+)', os.path.basename(csv_file))
            if not match: continue
            group_num = match.group(1)
            
            df = pd.read_csv(csv_file)
            df.columns = [c.lower().strip() for c in df.columns]
            col_id = next((c for c in df.columns if c == 'id'), None)
            
            if not col_id: continue

            cols_ignoradas = ['id', 'user story', 'user_story', 'story', 'text', 'desc']
            cols_defeito = [c for c in df.columns if c not in cols_ignoradas]

            gt_data[group_num] = {}
            for _, row in df.iterrows():
                sid = int(row[col_id])
                if sid not in gt_data[group_num]: gt_data[group_num][sid] = set()
                for defeito_col in cols_defeito:
                    if row[defeito_col] == 1 or str(row[defeito_col]).strip() == '1':
                        gt_data[group_num][sid].add(defeito_col)
        except: pass
    return gt_data

# ==============================================================================
# 2. CÁLCULOS
# ==============================================================================
def calcular_f1_story(pred_set, true_set):
    if not pred_set and not true_set: return 1.0
    if not pred_set or not true_set: return 0.0
    
    tp = len(pred_set.intersection(true_set))
    fp = len(pred_set - true_set)
    fn = len(true_set - pred_set)
    
    if tp == 0: return 0.0
    precision = tp / (tp + fp)
    recall = tp / (tp + fn)
    if precision + recall == 0: return 0.0
    return 2 * (precision * recall) / (precision + recall)

def limpar_e_ler_json(filepath):
    if os.path.getsize(filepath) == 0: return None
    content = None
    for enc in ['utf-8', 'utf-8-sig', 'latin-1', 'cp1252']:
        try:
            with open(filepath, 'r', encoding=enc) as f:
                content = f.read()
            break
        except: continue
    if not content: return None
    
    content = content.strip()
    if "```" in content:
        content = re.sub(r'^```[a-zA-Z]*\s*', '', content)
        content = re.sub(r'\s*```$', '', content)
    try:
        start = content.find('{')
        end = content.rfind('}')
        if start != -1 and end != -1:
            return json.loads(content[start:end+1])
    except: pass
    return None

# ==============================================================================
# 3. PROCESSAMENTO E GERAÇÃO DAS TABELAS INDIVIDUAIS
# ==============================================================================
def gerar_tabelas_detalhadas(gt_data):
    techniques = ['zero-shot', 'one-shot', 'few-shot']
    
    total_gerados = 0

    for tech in techniques:
        tech_path = os.path.join(PROCESSED_DIR, tech)
        if not os.path.exists(tech_path): continue
        
        models = [d for d in os.listdir(tech_path) if os.path.isdir(os.path.join(tech_path, d))]
        
        for model in models:
            print(f"   Processando: {model} ({tech})...")
            model_path = os.path.join(tech_path, model)
            projects = [d for d in os.listdir(model_path) if os.path.isdir(os.path.join(model_path, d))]
            
            # LISTA PARA A TABELA DESTE MODELO/TÉCNICA
            # Colunas: Projeto | Média F1 | Desvio Padrão | CV (%)
            rows_for_table = []

            for project_folder in projects:
                # Identifica Grupo
                match = re.search(r'g(\d+)', project_folder)
                if not match: continue
                group_id = str(int(match.group(1)))
                if group_id not in gt_data: continue
                
                gt_project = gt_data[group_id]
                proj_path = os.path.join(model_path, project_folder)
                
                # Coleta F1 de cada uma das 5 execuções
                f1_runs = []
                
                exec_files = glob.glob(os.path.join(proj_path, "execution_*.txt")) + \
                             glob.glob(os.path.join(proj_path, "execution_*.json"))
                
                for exec_file in exec_files:
                    data = limpar_e_ler_json(exec_file)
                    if not data: continue
                    
                    pred_defects = {}
                    for d in data.get('defects', []):
                        sid = d.get('story_id')
                        dtype = str(d.get('defect_type', '')).strip().lower()
                        if sid:
                            if sid not in pred_defects: pred_defects[sid] = set()
                            pred_defects[sid].add(dtype)
                    
                    # F1 desta execução
                    all_ids = set(gt_project.keys()) | set(pred_defects.keys())
                    f1_list = [calcular_f1_story(pred_defects.get(sid, set()), gt_project.get(sid, set())) for sid in all_ids]
                    
                    if f1_list:
                        f1_runs.append(np.mean(f1_list))
                
                # Se tivermos execuções, calculamos a estatística do PROJETO
                if f1_runs:
                    media = np.mean(f1_runs)
                    dp = np.std(f1_runs)
                    cv = (dp / media * 100) if media > 0 else 0.0
                    
                    # Nome amigável do projeto
                    nome_projeto = project_folder # ex: g03-loudoun
                    
                    rows_for_table.append({
                        'Caso Base (Projeto)': nome_projeto,
                        'Média (F1)': media,
                        'Desvio Padrão': dp,
                        'CV (%)': f"{cv:.2f}%"
                    })

            # SALVAR TABELA INDIVIDUAL SE HOUVER DADOS
            if rows_for_table:
                df = pd.DataFrame(rows_for_table)
                # Formatação bonita
                df['Média (F1)'] = df['Média (F1)'].map('{:.2f}'.format)
                df['Desvio Padrão'] = df['Desvio Padrão'].map('{:.2f}'.format)
                
                # Nome do arquivo: Tabela_GPT-4_Zero-Shot.xlsx
                safe_model = model.replace("/", "-")
                filename = f"Tabela_{safe_model}_{tech}.xlsx"
                filepath = os.path.join(OUTPUT_DIR, filename)
                
                df.to_excel(filepath, index=False)
                total_gerados += 1

    print(f"\n✅ Concluído! {total_gerados} tabelas geradas em: {OUTPUT_DIR}")

if __name__ == "__main__":
    gt = carregar_ground_truth()
    if gt:
        gerar_tabelas_detalhadas(gt)