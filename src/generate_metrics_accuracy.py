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
OUTPUT_DIR = os.path.join(DATA_DIR, 'resultados_comparativos_modelo')

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ==============================================================================
# 1. CARREGAR GROUND TRUTH
# ==============================================================================
def carregar_ground_truth():
    print("🔍 Carregando Gabaritos...")
    gt_data = {} 
    csv_files = glob.glob(os.path.join(GT_DIR, "GT_Grupo_*.csv"))
    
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
                    val = row[defeito_col]
                    if val == 1 or str(val).strip() == '1':
                        gt_data[group_num][sid].add(defeito_col)
        except: pass
    return gt_data

# ==============================================================================
# 2. CÁLCULO DE MÉTRICAS
# ==============================================================================
def calcular_metricas_story(pred_set, true_set):
    if not pred_set and not true_set: return (1.0, 1.0, 1.0) 
    if not pred_set and true_set: return (0.0, 0.0, 0.0)
    if pred_set and not true_set: return (0.0, 0.0, 0.0)
    
    tp = len(pred_set.intersection(true_set))
    fp = len(pred_set - true_set)
    fn = len(true_set - pred_set)
    
    p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * (p * r) / (p + r) if (p + r) > 0 else 0.0
        
    return (p, r, f1)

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
# 3. PROCESSAMENTO
# ==============================================================================
def processar_dados(gt_data):
    # Estrutura: dados_consolidados[modelo] = lista de dicionários (linhas)
    dados_consolidados = {}
    
    techniques = ['zero-shot', 'one-shot', 'few-shot']
    
    for tech in techniques:
        tech_path = os.path.join(PROCESSED_DIR, tech)
        if not os.path.exists(tech_path): continue
        
        models = [d for d in os.listdir(tech_path) if os.path.isdir(os.path.join(tech_path, d))]
        
        for model in models:
            if model not in dados_consolidados: dados_consolidados[model] = []
            
            print(f"   Lendo: {model} ({tech})...")
            model_path = os.path.join(tech_path, model)
            projects = [d for d in os.listdir(model_path) if os.path.isdir(os.path.join(model_path, d))]
            
            for project_folder in projects:
                match = re.search(r'g(\d+)', project_folder)
                if not match: continue
                group_id = str(int(match.group(1)))
                if group_id not in gt_data: continue
                
                gt_project = gt_data[group_id]
                proj_path = os.path.join(model_path, project_folder)
                
                exec_files = glob.glob(os.path.join(proj_path, "execution_*.txt")) + \
                             glob.glob(os.path.join(proj_path, "execution_*.json"))
                
                run_f1s, run_precs, run_recs = [], [], []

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
                    
                    all_ids = set(gt_project.keys()) | set(pred_defects.keys())
                    p_list, r_list, f_list = [], [], []
                    
                    for sid in all_ids:
                        p, r, f = calcular_metricas_story(pred_defects.get(sid, set()), gt_project.get(sid, set()))
                        p_list.append(p)
                        r_list.append(r)
                        f_list.append(f)
                    
                    if f_list:
                        run_f1s.append(np.mean(f_list))
                        run_precs.append(np.mean(p_list))
                        run_recs.append(np.mean(r_list))
                
                # Guarda a média das 5 runs para essa combinação (Modelo, Tech, Projeto)
                if run_f1s:
                    dados_consolidados[model].append({
                        'Projeto': project_folder,
                        'Técnica': tech,
                        'Precision': np.mean(run_precs),
                        'Recall': np.mean(run_recs),
                        'F1-Score': np.mean(run_f1s)
                    })

    return dados_consolidados

# ==============================================================================
# 4. GERAÇÃO DAS TABELAS (PIVOTAGEM)
# ==============================================================================
def gerar_excels_comparativos(dados_consolidados):
    if not dados_consolidados:
        print("❌ Nenhum dado processado.")
        return

    for model, rows in dados_consolidados.items():
        if not rows: continue
        
        df = pd.DataFrame(rows)
        
        # PIVOTAGEM MÁGICA
        # Queremos: Index=Projeto, Colunas=(Técnica, Métrica)
        pivot_df = df.pivot(index='Projeto', columns='Técnica', values=['Precision', 'Recall', 'F1-Score'])
        
        # O Pandas cria colunas MultiIndex assim: (Precision, zero-shot), (Recall, zero-shot)...
        # Vamos inverter para: (zero-shot, Precision), (zero-shot, Recall)...
        pivot_df = pivot_df.swaplevel(0, 1, axis=1)
        
        # Ordenação Personalizada das Colunas
        # Queremos Zero -> One -> Few, e dentro de cada um: P -> R -> F1
        cols_order = []
        for t in ['zero-shot', 'one-shot', 'few-shot']:
            for m in ['Precision', 'Recall', 'F1-Score']:
                if (t, m) in pivot_df.columns:
                    cols_order.append((t, m))
        
        # Reordena
        final_df = pivot_df[cols_order]
        
        # Salvar
        safe_model = model.replace("/", "-")
        filename = os.path.join(OUTPUT_DIR, f"Comparativo_{safe_model}.xlsx")
        
        # Arredonda para 2 casas para ficar bonito no Excel
        final_df.round(4).to_excel(filename)
        print(f"✅ Tabela gerada: {filename}")

if __name__ == "__main__":
    gt = carregar_ground_truth()
    if gt:
        data = processar_dados(gt)
        gerar_excels_comparativos(data)