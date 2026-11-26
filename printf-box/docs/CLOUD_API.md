# printf cloud ↔ box contract (proposal)

The box only makes **outbound** HTTPS calls, so it works behind any shop
router or college network. Every call sends `Authorization: Bearer <box token>`.
The cloud issues one token per box when the shop is onboarded.

## 1. Poll for paid orders
`GET /box/v1/orders?status=paid` (every ~5 s; switch to long-poll/WebSocket later)

```json
[{
  "id": "ord_9f2c",
  "customer_name": "Asha R",
  "customer_phone": "98450xxxxx",
  "options": {"copies": 2, "color": false, "duplex": true, "paper": "A4",
              "page_range": "1-20", "binding": "spiral", "notes": "transparent cover"},
  "files": [{"name": "dbms-record.pdf", "url": "https://files.printf.../signed-url"}]
}]
```
`binding` ∈ `none | staple | spiral | soft | hard`. `url`s should be short-lived signed URLs.

## 2. Claim it
`POST /box/v1/orders/{id}/claim` `{"pickup_code": "7YCR"}`.
After a claim, the order stops showing up in step 1. The box de-duplicates by `id`
anyway, so a lost claim response is harmless.

## 3. Status updates
`POST /box/v1/orders/{id}/status`
`{"status": "printing|finishing|ready|collected|failed", "pickup_code": "7YCR", "printer": "bw_laser", "error": ""}`

The cloud can then notify the student, for example "Your print is ready at Shop X, code 7YCR".
