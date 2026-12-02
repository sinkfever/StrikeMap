from dotenv import load_dotenv
from schwab.auth import easy_client

import dash
from dash import Dash, dcc, html, Input, Output, State, callback

import plotly
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

import datetime
import numpy as np
import pandas as pd
import os
import time

load_dotenv()



client = easy_client(
        api_key = os.getenv('SCHWAB_APP_KEY'),
        app_secret = os.getenv('SCHWAB_APP_SECRET'),
        callback_url = 'https://127.0.0.1:8182',
        token_path = os.getenv('SCHWAB_TOKEN_PATH')
)

TICKER = 'QQQ'
STRIKE_COUNT = 50

def pull_option_chain(client, ticker, strike_count = STRIKE_COUNT, from_date = datetime.date.today(), to_date = datetime.date.today()):
    return client.get_option_chain(
            contract_type = client.Options.ContractType('ALL'),
            symbol = ticker,
            strike_count = strike_count,
            from_date = from_date,
            to_date = to_date
    ).json()


def get_option_data(chain, data, ticker, side, single_data=False, strike_target=0):
    data_points = dict()
    if side == 'c':
        for date in chain['callExpDateMap']:
            for strike in chain['callExpDateMap'][date]:
                if strike_target == 0:
                    if single_data:
                       return float(chain['callExpDateMap'][date][strike][0][data])
                    data_points[float(strike)] = chain['callExpDateMap'][date][strike][0][data]
                else:
                    if float(strike) == strike_target:
                        if single_data:
                            return float(chain['callExpDateMap'][date][strike][0][data])
                        data_points[float(strike)] = chain['callExpDateMap'][date][strike][0][data]
    elif side == 'p':
        for date in chain['putExpDateMap']:
            for strike in chain['putExpDateMap'][date]:
                if strike_target == 0:
                    if single_data:
                       return float(chain['putExpDateMap'][date][strike][0][data])
                    data_points[float(strike)] = chain['putExpDateMap'][date][strike][0][data]
                else:
                    if float(strike) == strike_target:
                        if single_data:
                            return float(chain['putExpDateMap'][date][strike][0][data])
                        data_points[float(strike)] = chain['putExpDateMap'][date][strike][0][data]

    return data_points


# Options Volume Flow
# To scale up to multiple strikes instead of one, a dictionary should be returned
# Set a dictionary to be the previous volume set, if none exists yet, set the current as previous
# Get the new set of volume data in the next second, then use NumPy operations to subtract the difference
#   between the new and old volume data 
# DO NOT make the strike axis dynamic, as it can shift between each data set.


# Implied Volatility Flow
# Track the change in IV% per second at each strike.
# Remember to keep units consistent, if keeping it in regular base form (30.43, 21.83, etc.)
#   keep the unit change same, it is probably recommended to represent it like this
#   as no further math work is being used with the IV *for now*

app = dash.Dash(__name__)
app.layout = html.Div(
        [
            dcc.Graph(id = 'graph'),
            dcc.Interval(
                id = 'interval-component',
                interval = 1000,
                n_intervals = 0
            ),
            dcc.Store(id='prev-volume', storage_type='memory'),
            dcc.Store(id='prev-volatility', storage_type='memory')
        ]
)

# Volume Hypothesis 2
# If option transactions are closer to a normal curve rather than random buying points:
#   (An approximate normal curve would have the peak of transactions at spot, and decrease accordingly
#       on each side)
# Then it could signify heavier moves, we also need sizing of transactions to be high.
#   TODO: Find a way to determine usual transaction sizing for the day.
# 
# For now, strictly for the hypothesis:
# Assume activity on the call side will result in bullish action
#   and put side will result in bearish action on price. This is 
#   very likely not true at all due to calls and puts having both bullish
#   and bearish strategies, but it's worth checking for hidden correlations
#   

def compute_flow(cur, prev, elapsed_time):
    cur_series = pd.Series(cur)
    prev_series = pd.Series(prev)
    cur_series.index = cur_series.index.astype(float)
    prev_series.index = prev_series.index.astype(float)
    return ((cur_series - prev_series).dropna() / elapsed_time).sort_index()

@app.callback(
        Output('graph', 'figure'),
        Output('prev-volume', 'data'),
        Output('prev-volatility', 'data'),
        Input('interval-component', "n_intervals"),
        State('prev-volume', 'data'),
        State('prev-volatility', 'data')
)

def update_graph(n, prev_volume, prev_volatility):
    fig = make_subplots(rows=2, cols=2, shared_yaxes=True, subplot_titles=(
            "Call Volume Flow",
            "Put Volume Flow",
            "Call IV% Rate of Change",
            "Put IV% Rate of Change"
        )
    )

    chain_data = pull_option_chain(client, TICKER)

    current_volume = {
        'c': get_option_data(chain_data, data='totalVolume', ticker=TICKER, side='c'),
        'p': get_option_data(chain_data, data='totalVolume', ticker=TICKER, side='p')
    }

    current_volatility = {
        'c': get_option_data(chain_data, data='volatility', ticker=TICKER, side='c'),
        'p': get_option_data(chain_data, data='volatility', ticker=TICKER, side='p'), 
    }

    if not prev_volume or 'c' not in prev_volume or 'p' not in prev_volume:
        return fig, current_volume, current_volatility

    print('================================================\n')

    vol_rate_of_change = compute_flow(current_volume['c'], prev_volume['c'], 1)
    fig.add_trace(go.Bar(x=vol_rate_of_change.index, y=vol_rate_of_change.values, name='Calls'), row=1, col=1)
    print(f'Call Volume RoC: {np.average(vol_rate_of_change)} contracts per second')

    vol_rate_of_change = compute_flow(current_volume['p'], prev_volume['p'], 1)
    fig.add_trace(go.Bar(x=vol_rate_of_change.index, y=vol_rate_of_change.values, name='Puts'), row=1, col=2)
    print(f'Put Volume RoC: {np.average(vol_rate_of_change)} contracts per second')

    iv_rate_of_change = compute_flow(current_volatility['c'], prev_volatility['c'], 1)
    fig.add_trace(go.Bar(x=iv_rate_of_change.index, y=iv_rate_of_change.values, name='Calls'), row=2, col=1)
    print(f'Call IV% RoC: {np.average(iv_rate_of_change)} points per second')

    iv_rate_of_change = compute_flow(current_volatility['p'], prev_volatility['p'], 1)
    fig.add_trace(go.Bar(x=iv_rate_of_change.index, y=iv_rate_of_change.values, name='Puts'), row=2, col=2)
    print(f'Put IV% RoC: {np.average(iv_rate_of_change)} points per second')

    print('================================================\n')

    fig.update_layout(height=800)
    
    fig.update_layout(
        font=dict(
        family="Courier New, monospace",
        size=15,  # Set the font size here
    )
)
    fig.add_vline(x=chain_data['underlyingPrice'], line_dash='dash')

    return fig, current_volume, current_volatility

if __name__ == '__main__':
    app.run(debug=True)
