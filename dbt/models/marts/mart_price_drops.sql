{#
  Só as reduções de preço. is_significant marca quedas de pelo menos
  var('price_drop_threshold_pct') por cento (10% por padrão), o que responde
  "quais produtos caíram mais de 10% na semana?" com um filtro por data.
#}
select
    product_id,
    snapshot_date,
    previous_snapshot_date,
    days_since_previous,
    product,
    station_name,
    brand,
    city,
    state,
    region,
    unit,
    previous_price,
    price,
    previous_price - price as drop_amount,
    -price_change_pct as drop_pct,
    -price_change_pct >= {{ var('price_drop_threshold_pct') }} as is_significant
from {{ ref('mart_price_changes') }}
where price_change < 0
