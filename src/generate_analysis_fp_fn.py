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
OUTPUT_FILE = os.path.join(DATA_DIR, 'Analise_Erros_FP_FN_Sintatico_Pragmatico.xlsx')

# TAXONOMIA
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

# ==============================================================================
# 1. CARREGAR GABARITO (Ground Truth)
# ==============================================================================
def carregar_ground_truth():
    print("🔍 Carregando Gabaritos...")
    gt_data = {} # {group_id: {(story_id, defect_type), ...}}
    
    csv_files = glob.glob(os.path.join(GT_DIR, "GT_Grupo_*.csv"))
    
    for csv_file in csv_files:
        try:
            match = re.search(r'GT_Grupo_(\d+)', os.path.basename(csv_file))
            if not match: continue
            group_num = str(int(match.group(1)))
            
            df = pd.read_csv(csv_file)
            df.columns = [c.lower().strip() for c in df.columns]
            
            col_id = next((c for c in df.columns if c == 'id'), None)
            if not col_id: continue

            # Identifica colunas de defeito
            cols_ignoradas = ['id', 'user story', 'user_story', 'story', 'text', 'desc']
            cols_defeito = [c for c in df.columns if c not in cols_ignoradas]

            gt_data[group_num] = set()

            for _, row in df.iterrows():
                sid = int(row[col_id])
                for col in cols_defeito:
                    if row[col] == 1 or str(row[col]).strip() == '1':
                        # Armazena tupla (ID_Historia, Tipo_Defeito)
                        gt_data[group_num].add((sid, col))
                        
        except Exception as e:
            print(f"Erro GT {csv_file}: {e}")
            
    return gt_data

# ==============================================================================
# 2. FUNÇÕES AUXILIARES
# ==============================================================================
def get_categoria(defect_type):
    if defect_type in TAXONOMIA['Sintatico']: return 'Sintatico'
    if defect_type in TAXONOMIA['Pragmatico']: return 'Pragmatico'
    return 'Outro'

def limpar_e_ler_json(filepath):
    if os.path.getsize(filepath) == 0: return None
    content = None
    for enc in ['utf-8', 'utf-8-sig', 'latin-1']:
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
# 3. PROCESSAMENTO PRINCIPAL
# ==============================================================================
def processar_erros(gt_data):
    rows = []
    
    techniques = ['zero-shot', 'one-shot', 'few-shot']
    
    for tech in techniques:
        tech_path = os.path.join(PROCESSED_DIR, tech)
        if not os.path.exists(tech_path): continue
        
        models = [d for d in os.listdir(tech_path) if os.path.isdir(os.path.join(tech_path, d))]
        
        for model in models:
            print(f"   Analisando Erros: {model} ({tech})...")
            model_path = os.path.join(tech_path, model)
            projects = [d for d in os.listdir(model_path) if os.path.isdir(os.path.join(model_path, d))]
            
            for project_folder in projects:
                match = re.search(r'g(\d+)', project_folder)
                if not match: continue
                group_id = str(int(match.group(1)))
                if group_id not in gt_data: continue
                
                gt_set = gt_data[group_id] # Conjunto Verdadeiro {(sid, tipo), ...}
                
                proj_path = os.path.join(model_path, project_folder)
                exec_files = glob.glob(os.path.join(proj_path, "execution_*.txt")) + \
                             glob.glob(os.path.join(proj_path, "execution_*.json"))
                
                # Acumuladores para as 5 runs (para tirar média depois)
                stats_runs = [] 

                for exec_file in exec_files:
                    data = limpar_e_ler_json(exec_file)
                    if not data: continue
                    
                    # Constrói conjunto de Predições desta Run
                    pred_set = set()
                    for d in data.get('defects', []):
                        sid = d.get('story_id')
                        dtype = str(d.get('defect_type', '')).strip().lower()
                        if sid:
                            pred_set.add((sid, dtype))
                    
                    # CÁLCULO DE CONJUNTOS (A Mágica dos Conjuntos)
                    # FP = Predito - Real (O que sobrou na predição)
                    fp_set = pred_set - gt_set
                    # FN = Real - Predito (O que faltou na predição)
                    fn_set = gt_set - pred_set
                    
                    # Contagem Categorizada
                    run_stats = {
                        'FP_Total': len(fp_set),
                        'FP_Sint': 0, 'FP_Prag': 0,
                        'FN_Total': len(fn_set),
                        'FN_Sint': 0, 'FN_Prag': 0
                    }
                    
                    # Classifica os FPs (Alucinações)
                    for _, dtype in fp_set:
                        cat = get_categoria(dtype)
                        if cat == 'Sintatico': run_stats['FP_Sint'] += 1
                        elif cat == 'Pragmatico': run_stats['FP_Prag'] += 1
                        
                    # Classifica os FNs (Omissões)
                    for _, dtype in fn_set:
                        cat = get_categoria(dtype)
                        if cat == 'Sintatico': run_stats['FN_Sint'] += 1
                        elif cat == 'Pragmatico': run_stats['FN_Prag'] += 1
                        
                    stats_runs.append(run_stats)
                
                # Média das Runs para este Projeto
                if stats_runs:
                    avg_stats = {}
                    for k in stats_runs[0].keys():
                        avg_stats[k] = np.mean([r[k] for r in stats_runs])
                    
                    rows.append({
                        'Modelo': model,
                        'Técnica': tech,
                        'Projeto': project_folder,
                        
                        # Alucinações (FP)
                        'Média FP Total': avg_stats['FP_Total'],
                        'Média FP Sintático': avg_stats['FP_Sint'],
                        'Média FP Pragmático': avg_stats['FP_Prag'],
                        
                        # Omissões (FN)
                        'Média FN Total': avg_stats['FN_Total'],
                        'Média FN Sintático': avg_stats['FN_Sint'],
                        'Média FN Pragmático': avg_stats['FN_Prag']
                    })

    return pd.DataFrame(rows)

# ==============================================================================
# GERAÇÃO DO EXCEL
# ==============================================================================
def gerar_excel(df):
    if df.empty:
        print("❌ Nenhum dado gerado.")
        return

    with pd.ExcelWriter(OUTPUT_FILE) as writer:
        # Aba 1: Dados Completos
        df.to_excel(writer, sheet_name='Detalhamento Completo', index=False)
        
        # Aba 2: Resumo por Modelo (Média de todos os projetos)
        # Agrupa projetos e tira média
        df_resumo = df.groupby(['Modelo', 'Técnica']).mean(numeric_only=True).reset_index()
        df_resumo.to_excel(writer, sheet_name='Resumo por Modelo', index=False)
        
    print(f"\n✅ Análise de Erros (FP/FN) salva em:\n   {OUTPUT_FILE}")
    print("\nExemplo (Primeira Linha):")
    print(df.head(1).T)

if __name__ == "__main__":
    gt = carregar_ground_truth()
    if gt:
        df = processar_erros(gt)
        gerar_excel(df)