{#
  Preço médio semanal por combustível e UF, para acompanhar a tendência sem o
  ruído de qual posto foi visitado em cada dia.
#}
select
    cast(date_trunc('week', snapshot_date) as date) as week_start,
    product,
    state,
    region,
    unit,
    count(distinct product_id) as stations,
    round(avg(price), 3) as avg_price,
    min(price) as min_price,
    max(price) as max_price
from {{ ref('int_price_history') }}
group by 1, 2, 3, 4, 5
