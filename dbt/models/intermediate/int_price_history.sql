{#
  Histórico de preços válidos, com o snapshot anterior de cada produto ao
  lado. É a base de todos os marts: a variação sempre compara uma coleta com
  a coleta anterior do mesmo posto e combustível.
#}
with valid_prices as (
    select *
    from {{ ref('stg_prices') }}
    where price is not null
      and price > 0
)

select
    product_id,
    snapshot_date,
    product,
    station_cnpj,
    station_name,
    brand,
    city,
    state,
    region,
    unit,
    price,
    currency_id,
    lag(price) over by_product as previous_price,
    lag(snapshot_date) over by_product as previous_snapshot_date,
    row_number() over (
        partition by product_id order by snapshot_date desc
    ) = 1 as is_latest_snapshot
from valid_prices
window by_product as (partition by product_id order by snapshot_date)
