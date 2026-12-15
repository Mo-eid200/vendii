-- Prices in the Owner Dashboard are net; VAT is added on top at checkout and shown in every customer price
-- (Albanian consumer law: prices shown to consumers are final, VAT included). Standard Albanian VAT: 20% (Law 92/2014).
INSERT INTO admin.settings (key, value, description) VALUES
  ('billing.prices_include_vat', 'false',
   'false = prices set in the dashboard are net and VAT is added on top at checkout; true = they already include VAT')
ON CONFLICT (key) DO NOTHING;

UPDATE admin.settings SET description = 'VAT rate in percent added to every sale (Albania standard rate: 20%). Set 0 while the company is not VAT-registered.'
 WHERE key = 'billing.vat_pct';
