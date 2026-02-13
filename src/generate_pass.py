import os
import json
import glob
import pandas as pd
import numpy as np
import re
import matplotlib.pyplot as plt
import seaborn as sns

# ==============================================================================
# CONFIGURAÇÕES DE CAMINHOS
# ==============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
PROCESSED_DIR = os.path.join(DATA_DIR, 'processed')
GT_DIR = os.path.join(DATA_DIR, 'ground_truth', 'final') 
OUTPUT_DIR = os.path.join(DATA_DIR, 'pass_k_analysis')

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ==============================================================================
# 1. CARREGAMENTO DO GROUND TRUTH (FORMATO MATRIZ 0/1)
# ==============================================================================
def carregar_ground_truth():
    print("🔍 Carregando Gabaritos (Modo Matriz)...")
    gt_data = {} 
    
    csv_files = glob.glob(os.path.join(GT_DIR, "GT_Grupo_*.csv"))
    
    if not csv_files:
        print(f"❌ ERRO: Nenhum CSV encontrado em {GT_DIR}")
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

            # Identifica colunas de defeito (tudo que não é metadado)
            cols_ignoradas = ['id', 'user story', 'user_story', 'story', 'text', 'desc']
            cols_defeito = [c for c in df.columns if c not in cols_ignoradas]

            gt_data[group_num] = {}

            for _, row in df.iterrows():
                sid = int(row[col_id])
                if sid not in gt_data[group_num]: gt_data[group_num][sid] = set()
                
                for defeito_col in cols_defeito:
                    # Se valor for 1, adiciona o nome da coluna como defeito
                    val = row[defeito_col]
                    if val == 1 or str(val).strip() == '1':
                        gt_data[group_num][sid].add(defeito_col)
        except Exception as e:
            print(f"⚠️ Erro ao ler {os.path.basename(csv_file)}: {e}")

    return gt_data

# ==============================================================================
# 2. FUNÇÕES AUXILIARES DE CÁLCULO E LEITURA
# ==============================================================================
def calcular_recall(pred_set, true_set):
    # Se não há defeitos reais e o modelo não achou nada = Recall 1.0 (Correto)
    if not true_set: return 1.0 if not pred_set else 0.0 
    if not pred_set: return 0.0
    
    tp = len(pred_set.intersection(true_set))
    fn = len(true_set - pred_set)
    
    if tp + fn == 0: return 0.0
    return tp / (tp + fn)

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
    
    # Remove blocos markdown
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
# 3. CÁLCULO DO PASS@K vs MÉDIA
# ==============================================================================
def calcular_pass_k(gt_data):
    results = []
    
    # Define qual técnica será usada para o gráfico (Geralmente Few-Shot é a melhor)
    TARGET_TECH = 'few-shot' 
    print(f"🚀 Calculando Pass@5 para a técnica: {TARGET_TECH}")
    
    tech_path = os.path.join(PROCESSED_DIR, TARGET_TECH)
    if not os.path.exists(tech_path): 
        print("❌ Pasta da técnica não encontrada.")
        return []
    
    models = [d for d in os.listdir(tech_path) if os.path.isdir(os.path.join(tech_path, d))]
    
    for model in models:
        print(f"   Analisando {model}...")
        model_path = os.path.join(tech_path, model)
        projects = [d for d in os.listdir(model_path) if os.path.isdir(os.path.join(model_path, d))]
        
        # 1. Para calcular a MÉDIA: Lista de recalls de cada run individual
        recalls_individual_runs = [] 
        
        # 2. Para calcular o PASS@5: União de predições por história
        # Estrutura: {group_id: {story_id: set(todos_defeitos_das_5_runs)}}
        story_predictions_union = {} 
        
        for project_folder in projects:
            match = re.search(r'g(\d+)', project_folder)
            if not match: continue
            group_id = str(int(match.group(1)))
            if group_id not in gt_data: continue
            
            gt_project = gt_data[group_id]
            proj_path = os.path.join(model_path, project_folder)
            
            exec_files = glob.glob(os.path.join(proj_path, "execution_*.txt")) + \
                         glob.glob(os.path.join(proj_path, "execution_*.json"))
            
            if group_id not in story_predictions_union: story_predictions_union[group_id] = {}

            for exec_file in exec_files:
                data = limpar_e_ler_json(exec_file)
                if not data: continue
                
                # Defeitos desta run específica
                run_preds = {}
                for d in data.get('defects', []):
                    sid = d.get('story_id')
                    # Normaliza nome do defeito para bater com o CSV
                    dtype = str(d.get('defect_type', '')).strip().lower()
                    if sid:
                        if sid not in run_preds: run_preds[sid] = set()
                        run_preds[sid].add(dtype)
                        
                        # --- LÓGICA DO PASS@5 (ACUMULAR NA UNIÃO) ---
                        if sid not in story_predictions_union[group_id]: 
                            story_predictions_union[group_id][sid] = set()
                        story_predictions_union[group_id][sid].add(dtype)
                
                # --- LÓGICA DA MÉDIA (CALCULAR RECALL DESTA RUN) ---
                all_ids = set(gt_project.keys())
                run_recalls = [calcular_recall(run_preds.get(sid, set()), gt_project.get(sid, set())) for sid in all_ids]
                if run_recalls:
                    recalls_individual_runs.append(np.mean(run_recalls))

        # --- CÁLCULOS FINAIS DO MODELO ---
        
        # 1. Média (Average Recall)
        avg_recall = np.mean(recalls_individual_runs) if recalls_individual_runs else 0.0
        
        # 2. Pass@5 (Recall sobre a União)
        pass_k_recalls = []
        for grp_id, stories in story_predictions_union.items():
            gt_grp = gt_data[grp_id]
            # Calcula recall para cada história usando a UNIÃO das predições
            for sid in gt_grp.keys():
                pred_union = stories.get(sid, set())
                true_set = gt_grp.get(sid, set())
                pass_k_recalls.append(calcular_recall(pred_union, true_set))
        
        pass_5_score = np.mean(pass_k_recalls) if pass_k_recalls else 0.0
        
        results.append({
            'Modelo': model,
            'Average Recall': avg_recall,
            'Pass@5 Recall': pass_5_score,
            'Gap': pass_5_score - avg_recall
        })
        
    return pd.DataFrame(results)

# ==============================================================================
# 4. PLOTAGEM (SEM TÍTULO)
# ==============================================================================
def plotar_grafico(df):
    if df.empty: 
        print("❌ DataFrame vazio. Nada para plotar.")
        return

    # Ordenar pelo Pass@5 para visualização em escada
    df = df.sort_values('Pass@5 Recall', ascending=True)
    
    # Configurações do tema e figura
    sns.set_theme(style="whitegrid")
    
    # Tamanho ajustado para compensar ausência de título
    fig, ax = plt.subplots(figsize=(10, 5.5)) 
    
    y_pos = np.arange(len(df))
    height = 0.35
    
    # Barra Pass@5 (Laranja - Potencial)
    ax.barh(y_pos + height/2, df['Pass@5 Recall'], height, 
            label='Pass@5 (Potencial Latente)', color='#ff7f0e', alpha=0.9)
    
    # Barra Média (Azul - Execução Única)
    ax.barh(y_pos - height/2, df['Average Recall'], height, 
            label='Média (Execução Única)', color='#1f77b4', alpha=0.9)
    
    # Configurações dos Eixos
    ax.set_yticks(y_pos)
    ax.set_yticklabels(df['Modelo'], fontsize=10)
    ax.set_xlabel('Recall (Revocação)')
    ax.set_xlim(0, 1.0) # Eixo X vai de 0 a 100%
    
    # Legenda no canto inferior direito
    ax.legend(loc='lower right')
    
    # Adicionar anotações do Gap (Setas/Texto verde)
    for i, (pass_k, avg) in enumerate(zip(df['Pass@5 Recall'], df['Average Recall'])):
        gap = pass_k - avg
        # Só mostra se o gap for relevante visualmente (> 1.5%)
        if gap > 0.015:
            ax.annotate(f'+{gap:.2f}', 
                        xy=(pass_k, i + height/2), 
                        xytext=(5, 0), textcoords="offset points",
                        va='center', color='green', fontweight='bold', fontsize=9)

    plt.tight_layout()
    
    # Salvar a imagem limpa
    file_path = os.path.join(OUTPUT_DIR, 'Grafico_Pass_k_Gap_SemTitulo.png')
    plt.savefig(file_path, dpi=300, bbox_inches='tight')
    print(f"\n✅ Gráfico (sem título) salvo em:\n   {file_path}")
    
    # Salvar os dados em Excel para referência
    excel_path = os.path.join(OUTPUT_DIR, 'Tabela_Pass_k.xlsx')
    df.to_excel(excel_path, index=False)
    print(f"✅ Dados tabelados salvos em:\n   {excel_path}")

# ==============================================================================
# MAIN
# ==============================================================================
if __name__ == "__main__":
    gt = carregar_ground_truth()
    if gt:
        df = calcular_pass_k(gt)
        plotar_grafico(df)