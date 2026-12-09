import pandas as pd


def preprocess_data(df):
    processed_df = df.dropna()
    return pd.get_dummies(processed_df)
