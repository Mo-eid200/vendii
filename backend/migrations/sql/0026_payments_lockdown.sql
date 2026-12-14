-- Payments stay closed to customers until a real card gateway is live.
--
-- The owner's switch for test payments on the live site keeps its current value. What changes is what it covers:
-- it now opens test payments to staff only (checked on every request), so a customer can never mark their own
-- order paid. Everyone else sees "online payments are not available yet".

UPDATE admin.settings
   SET description = 'Allow test payments (no money moves) on the live site for staff only, to try promotions, banners '
                     'and plans before the card gateway is live. Customers always see "payments not available yet". '
                     'Turn off when the card gateway is set up.'
 WHERE key = 'payments.allow_test_in_production';

INSERT INTO admin.settings (key, value, description) VALUES
 ('payments.finance_email', '""',
  'Email that hears about payments that need a manual refund (for example a payment that arrived after its order closed). Empty means log only.')
ON CONFLICT (key) DO NOTHING;
