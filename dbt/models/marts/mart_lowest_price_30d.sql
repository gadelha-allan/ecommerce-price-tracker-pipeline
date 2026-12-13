{#
  Menor preço de cada produto nos últimos 30 dias, contados a partir da
  coleta mais recente da base (as_of_date), e não de current_date: assim o
  mart continua correto quando a ANP atrasa a publicação.
#}
with as_of as (
    select max(snapshot_date) as as_of_date
    from {{ ref('int_price_history') }}
),

last_30_days as (
    select history.*, as_of.as_of_date
    from {{ ref('int_price_history') }} as history
    cross join as_of
    where history.snapshot_date > as_of.as_of_date - 30
),

ranked as (
    select
        *,
        row_number() over (
            partition by product_id order by price asc, snapshot_date desc
        ) as rank_lowest,
        row_number() over (
            partition by product_id order by snapshot_date desc
        ) as rank_latest,
        max(price) over (partition by product_id) as highest_price_30d,
        count(*) over (partition by product_id) as snapshots_30d
    from last_30_days
)

select
    latest.product_id,
    latest.product,
    latest.station_name,
    latest.brand,
    latest.city,
    latest.state,
    latest.region,
    latest.unit,
    latest.snapshot_date as latest_snapshot_date,
    latest.price as latest_price,
    lowest.price as lowest_price_30d,
    lowest.snapshot_date as lowest_price_date,
    latest.highest_price_30d,
    latest.snapshots_30d,
    latest.price = lowest.price as is_at_lowest,
    round(100 * (latest.price - lowest.price) / lowest.price, 2) as pct_above_lowest,
    latest.as_of_date
from ranked as latest
inner join ranked as lowest
    on latest.product_id = lowest.product_id
   and lowest.rank_lowest = 1
where latest.rank_latest = 1
