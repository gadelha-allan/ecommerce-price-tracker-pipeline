{#
  Quarentena: snapshots que não entram nos marts porque o preço é nulo ou
  não positivo. Ficam aqui para investigação, em vez de virarem zero.
#}
select
    product_id,
    snapshot_date,
    product,
    station_name,
    city,
    state,
    price,
    extracted_at,
    case
        when price is null then 'preço nulo'
        else 'preço não positivo'
    end as reason
from {{ ref('stg_prices') }}
where price is null
   or price <= 0
