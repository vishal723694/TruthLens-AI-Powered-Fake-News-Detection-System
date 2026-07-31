import plotly.graph_objects as go


def confidence_chart(confidence):
    fig = go.Figure()
    fig.add_bar(x=["Confidence"], y=[confidence])
    return fig
