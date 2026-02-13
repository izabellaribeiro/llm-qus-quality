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
OUTPUT_FILE = os.path.join(DATA_DIR, 'Tabela_Defeitos_Sintatico_Pragmatico_Por_Grupo.xlsx')

# TAXONOMIA QUS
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
# FUNÇÕES AUXILIARES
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
# PROCESSAMENTO PRINCIPAL
# ==============================================================================
def processar_tudo():
    rows = []
    
    techniques = ['zero-shot', 'one-shot', 'few-shot']
    
    for tech in techniques:
        tech_path = os.path.join(PROCESSED_DIR, tech)
        if not os.path.exists(tech_path): continue
        
        models = [d for d in os.listdir(tech_path) if os.path.isdir(os.path.join(tech_path, d))]
        
        for model in models:
            print(f"   Processando: {model} ({tech})...")
            model_path = os.path.join(tech_path, model)
            projects = [d for d in os.listdir(model_path) if os.path.isdir(os.path.join(model_path, d))]
            
            for project_folder in projects:
                # Extrai nome do projeto
                proj_path = os.path.join(model_path, project_folder)
                
                exec_files = glob.glob(os.path.join(proj_path, "execution_*.txt")) + \
                             glob.glob(os.path.join(proj_path, "execution_*.json"))
                
                # Listas para guardar a contagem de cada uma das 5 execuções
                counts_sint = []
                counts_prag = []
                
                for exec_file in exec_files:
                    data = limpar_e_ler_json(exec_file)
                    if not data: continue
                    
                    sint_run = 0
                    prag_run = 0
                    
                    for d in data.get('defects', []):
                        dtype = str(d.get('defect_type', '')).strip().lower()
                        
                        if dtype in TAXONOMIA['Sintatico']:
                            sint_run += 1
                        elif dtype in TAXONOMIA['Pragmatico']:
                            prag_run += 1
                            
                    counts_sint.append(sint_run)
                    counts_prag.append(prag_run)
                
                # Calcula Média das execuções (se houve alguma execução válida)
                if counts_sint:
                    media_sint = np.mean(counts_sint)
                    media_prag = np.mean(counts_prag)
                    
                    rows.append({
                        'Modelo': model,
                        'Técnica': tech,
                        'Projeto': project_folder,
                        'Média Sintáticos': media_sint,
                        'Média Pragmáticos': media_prag,
                        'Total Médio': media_sint + media_prag
                    })

    return pd.DataFrame(rows)

# ==============================================================================
# GERAÇÃO DO EXCEL
# ==============================================================================
def gerar_excel(df):
    if df.empty:
        print("❌ Nenhum dado encontrado.")
        return

    # 1. Visão Tabela Dinâmica (Melhor para ler)
    # Index: Projeto
    # Colunas: Modelo -> Técnica -> [Sint, Prag]
    df_pivot = df.pivot_table(
        index='Projeto', 
        columns=['Modelo', 'Técnica'], 
        values=['Média Sintáticos', 'Média Pragmáticos']
    )
    
    # Salvar
    with pd.ExcelWriter(OUTPUT_FILE) as writer:
        df.to_excel(writer, sheet_name='Dados Brutos', index=False)
        try:
            df_pivot.to_excel(writer, sheet_name='Matriz Comparativa')
        except: pass
        
    print(f"\n✅ Tabela gerada com sucesso em:\n   {OUTPUT_FILE}")
    print("\nExemplo das primeiras linhas:")
    print(df.head())

if __name__ == "__main__":
    df = processar_tudo()
    gerar_excel(df)