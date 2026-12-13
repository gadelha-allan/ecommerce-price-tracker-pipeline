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
    -- Preço nulo segue nulo: vai para int_price_quarantine e dispara o teste
    -- not_null (warn), em vez de virar zero e distorcer médias e mínimos.
    cast(price as numeric(10, 3)) as price,
    currency_id,
    extracted_at
from source
