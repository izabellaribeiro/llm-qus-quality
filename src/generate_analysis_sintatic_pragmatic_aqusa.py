import os
import glob
import pandas as pd
import re

# ==============================================================================
# CONFIGURAÇÕES
# ==============================================================================
BASE_DIR = "data"
AQUSA_DIR = os.path.join(BASE_DIR, "processed_normalized/baseline_aqusa")
OUTPUT_FILE = os.path.join(BASE_DIR, "Analise_AQUSA_Categorias.xlsx")

CATEGORIAS = {
    'Sintatico': [
        'well_formed.no_role', 'well_formed.no_means', 
        'minimal.punctuation', 'minimal.brackets'
    ],
    'Pragmatico': [
        'atomic.conjunctions', 'minimal.indicator_repetition', 
        'unique.identical', 'uniform.uniform'
    ]
}

def analisar_aqusa():
    aqusa_files = glob.glob(os.path.join(AQUSA_DIR, "*.csv"))
    if not aqusa_files:
        print("❌ Nenhum arquivo AQUSA encontrado.")
        return

    # Acumuladores
    total_deteccoes = {k: 0 for k in CATEGORIAS['Sintatico'] + CATEGORIAS['Pragmatico']}
    total_historias = 0
    
    detalhes_por_projeto = []

    print(f"📂 Processando {len(aqusa_files)} arquivos do AQUSA...")

    for f in aqusa_files:
        df = pd.read_csv(f)
        df.columns = [c.lower().strip() for c in df.columns]
        
        total_historias += len(df)
        
        # Identifica colunas presentes que batem com nossa taxonomia
        cols_presentes = [c for c in df.columns if c in total_deteccoes]
        
        row_proj = {'Projeto': os.path.basename(f), 'Total Histórias': len(df)}
        
        for col in cols_presentes:
            # Conta quantos '1' tem na coluna
            count = df[col].sum()
            total_deteccoes[col] += count
            row_proj[col] = count
            
        detalhes_por_projeto.append(row_proj)

    # Cria Resumo Geral
    resumo_rows = []
    for cat_name, criterios in CATEGORIAS.items():
        subtotal = 0
        for crit in criterios:
            qtd = total_deteccoes[crit]
            subtotal += qtd
            resumo_rows.append({
                'Categoria': cat_name,
                'Critério': crit,
                'Total Detectado (Todos Projetos)': qtd,
                'Média por História': qtd / total_historias if total_historias > 0 else 0
            })
        
        # Linha de total da categoria
        resumo_rows.append({
            'Categoria': f"TOTAL {cat_name.upper()}",
            'Critério': '-',
            'Total Detectado (Todos Projetos)': subtotal,
            'Média por História': subtotal / total_historias if total_historias > 0 else 0
        })

    # Salva
    df_detalhes = pd.DataFrame(detalhes_por_projeto)
    df_resumo = pd.DataFrame(resumo_rows)
    
    with pd.ExcelWriter(OUTPUT_FILE) as writer:
        df_resumo.to_excel(writer, sheet_name='Resumo Geral', index=False)
        df_detalhes.to_excel(writer, sheet_name='Por Projeto', index=False)
        
    print(f"\n✅ Análise AQUSA salva em: {OUTPUT_FILE}")
    print("\n--- RESUMO RÁPIDO ---")
    print(df_resumo[['Categoria', 'Critério', 'Total Detectado (Todos Projetos)']])

if __name__ == "__main__":
    analisar_aqusa()