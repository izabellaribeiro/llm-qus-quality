import os
import json
import glob
import pandas as pd
import numpy as np
import re
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.metrics import matthews_corrcoef

# ==============================================================================
# CONFIGURAÇÕES
# ==============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
PROCESSED_DIR = os.path.join(DATA_DIR, 'processed')
GT_DIR = os.path.join(DATA_DIR, 'ground_truth', 'final') 
OUTPUT_DIR = os.path.join(DATA_DIR, 'analise_mcc_graficos_v2')

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ==============================================================================
# 1. CARREGAMENTO DO GROUND TRUTH + CLASSES
# ==============================================================================
def carregar_ground_truth():
    print("🔍 Carregando Gabaritos e Classes...")
    gt_data = {} 
    gt_classes = {} 
    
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
            cols_defeito.sort()
            
            gt_classes[group_num] = cols_defeito
            gt_data[group_num] = {}

            for _, row in df.iterrows():
                sid = int(row[col_id])
                if sid not in gt_data[group_num]: gt_data[group_num][sid] = set()
                
                for defeito_col in cols_defeito:
                    val = row[defeito_col]
                    if val == 1 or str(val).strip() == '1':
                        gt_data[group_num][sid].add(defeito_col)
        except Exception as e:
            print(f"⚠️ Erro ao ler GT {csv_file}: {e}")
            
    return gt_data, gt_classes

# ==============================================================================
# 2. CÁLCULO DE MCC
# ==============================================================================
def calcular_mcc_run(pred_dict, gt_dict, classes_list):
    y_true = []
    y_pred = []
    
    all_sids = sorted(list(gt_dict.keys()))
    
    for sid in all_sids:
        true_set = gt_dict.get(sid, set())
        pred_set = pred_dict.get(sid, set())
        
        for cls in classes_list:
            y_true.append(1 if cls in true_set else 0)
            y_pred.append(1 if cls in pred_set else 0)
            
    if len(set(y_true)) < 2 and len(set(y_pred)) < 2:
        return 0.0
        
    return matthews_corrcoef(y_true, y_pred)

# ==============================================================================
# 3. LEITURA ROBUSTA
# ==============================================================================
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
# 4. PROCESSAMENTO
# ==============================================================================
def processar_mcc(gt_data, gt_classes):
    rows = []
    techniques = ['zero-shot', 'one-shot', 'few-shot']
    
    for tech in techniques:
        tech_path = os.path.join(PROCESSED_DIR, tech)
        if not os.path.exists(tech_path): continue
        
        models = [d for d in os.listdir(tech_path) if os.path.isdir(os.path.join(tech_path, d))]
        
        for model in models:
            print(f"   Calculando MCC: {model} ({tech})...")
            model_path = os.path.join(tech_path, model)
            projects = [d for d in os.listdir(model_path) if os.path.isdir(os.path.join(model_path, d))]
            
            for project_folder in projects:
                match = re.search(r'g(\d+)', project_folder)
                if not match: continue
                group_id = str(int(match.group(1)))
                if group_id not in gt_data: continue
                
                gt_project = gt_data[group_id]
                classes_project = gt_classes[group_id]
                
                proj_path = os.path.join(model_path, project_folder)
                exec_files = glob.glob(os.path.join(proj_path, "execution_*.txt")) + \
                             glob.glob(os.path.join(proj_path, "execution_*.json"))
                
                mcc_runs = []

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
                    
                    mcc = calcular_mcc_run(pred_defects, gt_project, classes_project)
                    mcc_runs.append(mcc)
                
                if mcc_runs:
                    rows.append({
                        'Modelo': model,
                        'Técnica': tech,
                        'Projeto': project_folder, # Mantém nome original (g03-loudoun)
                        'MCC': np.mean(mcc_runs)
                    })
    
    return pd.DataFrame(rows)

# ==============================================================================
# 5. GERAR GRÁFICOS (VISUAL AJUSTADO)
# ==============================================================================
def plotar_graficos_mcc(df):
    if df.empty:
        print("❌ Nenhum dado para plotar.")
        return
    
    unique_models = df['Modelo'].unique()
    
    # Configuração de estilo para fundo branco e grade suave
    sns.set_theme(style="whitegrid")
    
    colors = {"zero-shot": "#e74c3c", "one-shot": "#3498db", "few-shot": "#2ecc71"}

    for model in unique_models:
        print(f"   Gerando gráfico para: {model}")
        
        subset = df[df['Modelo'] == model].copy()
        subset = subset.sort_values('Projeto')
        
        plt.figure(figsize=(12, 6))
        
        # Cria o Barplot
        chart = sns.barplot(
            data=subset,
            x='Projeto',
            y='MCC',
            hue='Técnica',
            palette=colors,
            edgecolor="black",
            linewidth=1
        )
        
        # --- AJUSTES VISUAIS SOLICITADOS ---
        
        # 1. Trava o eixo Y em 0 na base. 
        # Colocamos 1.05 no topo para dar um respiro para os rótulos de texto
        plt.ylim(0, 1.05) 
        
        # 2. Adiciona uma linha preta na base (y=0) para dar "chão"
        plt.axhline(0, color='black', linewidth=1.2)

        # 3. Textos do Eixo X retos (sem rotação)
        plt.xticks(rotation=0, fontsize=10)
        
        # Rótulos e Legenda
        plt.xlabel('Projeto (Grupo)', fontsize=12, fontweight='bold')
        plt.ylabel('MCC (Matthews Correlation Coefficient)', fontsize=12, fontweight='bold')
        
        # Legenda fora do gráfico para não cobrir barras
        plt.legend(title='Técnica', bbox_to_anchor=(1.01, 1), loc='upper left', borderaxespad=0.)
        
        # Rótulos de valor nas barras
        for container in chart.containers:
            chart.bar_label(container, fmt='%.2f', padding=3, fontsize=9, fontweight='bold')

        plt.tight_layout()
        
        safe_model = model.replace("/", "-")
        outfile = os.path.join(OUTPUT_DIR, f"Grafico_MCC_{safe_model}.png")
        plt.savefig(outfile, dpi=300)
        plt.close()
    
    # Salva dados tabulados
    df.pivot(index=['Modelo', 'Projeto'], columns='Técnica', values='MCC').to_excel(os.path.join(OUTPUT_DIR, "Dados_MCC_Tabulados.xlsx"))
    print(f"\n✅ Gráficos salvos em: {OUTPUT_DIR}")

if __name__ == "__main__":
    gt, classes = carregar_ground_truth()
    if gt:
        df_mcc = processar_mcc(gt, classes)
        plotar_graficos_mcc(df_mcc)