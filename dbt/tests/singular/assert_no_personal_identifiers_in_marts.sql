-- Privacy guard (docs/privacy.md): no raw 10-digit RNOKPP of an individual entrepreneur and no
-- real name of an individual may appear in marts.
select
    'dim_supplier.supplier_key' as location,
    supplier_key as value
from {{ ref('dim_supplier') }}
where {{ regexp_full_match('supplier_key', 'UA-EDR:[0-9]{10}') }}
union all
select
    'dim_supplier.supplier_name',
    supplier_name
from {{ ref('dim_supplier') }}
where is_individual and supplier_name not like 'Individual entrepreneur #%'
union all
select
    'dim_buyer.buyer_key',
    buyer_key
from {{ ref('dim_buyer') }}
where {{ regexp_full_match('buyer_key', 'UA-EDR:[0-9]{10}') }}
union all
select
    'fct_bids.tenderer_key',
    tenderer_key
from {{ ref('fct_bids') }}
where {{ regexp_full_match('tenderer_key', 'UA-EDR:[0-9]{10}') }}
union all
select
    'agg_supplier_spend_monthly.supplier_key',
    supplier_key
from {{ ref('agg_supplier_spend_monthly') }}
where {{ regexp_full_match('supplier_key', 'UA-EDR:[0-9]{10}') }}
