{#
  Variação de preço a cada coleta: uma linha por produto e data de coleta,
  comparando com a coleta anterior do mesmo posto e combustível. A ANP visita
  cada posto mais ou menos uma vez por semana, então days_since_previous
  mostra o intervalo real entre as duas coletas.
#}
select
    product_id,
    snapshot_date,
    previous_snapshot_date,
    snapshot_date - previous_snapshot_date as days_since_previous,
    product,
    station_name,
    brand,
    city,
    state,
    region,
    unit,
    previous_price,
    price,
    price - previous_price as price_change,
    round(100 * (price - previous_price) / previous_price, 2) as price_change_pct,
    case
        when price > previous_price then 'alta'
        when price < previous_price then 'queda'
        else 'estável'
    end as change_direction
from {{ ref('int_price_history') }}
where previous_price is not null
