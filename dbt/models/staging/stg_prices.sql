with source as (
    select * from {{ source('anp', 'price_snapshots') }}
)

select
    id as product_id,
    snapshot_date,
    product,
    station_cnpj,
    station_name,
    brand,
    city,
    state,
    region,
    unit,
    cast(coalesce(price, 0) as numeric(10, 3)) as price,
    currency_id,
    extracted_at
from source
