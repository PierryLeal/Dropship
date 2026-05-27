import requests, time

resp = requests.post(
    'https://developers.cjdropshipping.com/api2.0/v1/authentication/getAccessToken',
    json={'email': 'pierry_leal@hotmail.com', 'password': 'CJ5419510@api@41166640c76849939fbfafdcd9051918'},
    timeout=15
)
token = resp.json()['data']['accessToken']

tests = [
    {'productName': 'mop',        'pageSize': 5, 'warehouseCountryCode': 'BR'},
    {'productName': 'organizer',  'pageSize': 5, 'warehouseCountryCode': 'BR'},
    {'productName': 'mop',        'pageSize': 5, 'countryCode': 'BR'},
    {'productName': 'phone',      'pageSize': 5, 'warehouseCountryCode': 'BR'},
    {'productName': 'cleaning',   'pageSize': 5, 'warehouseCountryCode': 'BR'},
    {'productName': 'kitchen',    'pageSize': 5, 'warehouseCountryCode': 'BR'},
    {'productName': 'pet',        'pageSize': 5, 'warehouseCountryCode': 'BR'},
]

print("=== Testando filtros CJ para Brasil ===\n")
for params in tests:
    time.sleep(1.3)
    r = requests.get(
        'https://developers.cjdropshipping.com/api2.0/v1/product/list',
        headers={'CJ-Access-Token': token},
        params={'pageNum': 1, **params},
        timeout=20
    )
    data = r.json()
    prods = data.get('data', {}).get('list', [])
    kw = params.get('productName')
    wh = params.get('warehouseCountryCode', params.get('countryCode', '-'))
    print(f"[{kw}] warehouse={wh}: {len(prods)} produtos")
    for p in prods[:3]:
        name = (p.get('productNameEn') or str(p.get('productName', '')))[:65]
        price = p.get('sellPrice', '?')
        ship = p.get('shippingCountryCodes') or []
        print(f"  USD {price} | {name}")
        print(f"  ships to: {ship[:5]}")
    print()
