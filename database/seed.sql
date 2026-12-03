-- Fictitious accounts for development. Never load them in production.
-- Password for all four: MedNav-dev-2026 (salted scrypt hashes, made with Werkzeug).

INSERT INTO users (id, username, full_name, password_hash, role, created_at) VALUES
  (1, 'amina.standard', 'Amina Démo',
   'scrypt:32768:8:1$1lXAQApv6vUfrVyn$2c599c14df534c3b562f70bcf18533d120f590c090825ca64b5f1eb677182cfb96505c51f2fe9a14e57a64d8715931363cdcd62a6099b3042649b222df1543d1',
   'STANDARD', UTC_TIMESTAMP(6)),
  (2, 'lina.standard', 'Lina Démo',
   'scrypt:32768:8:1$KSaFOYfaMxKFDud9$9fc14a694f36427522a6891a7559fc7a19ffde14ff9d3013f7b09c4d2be70a105349cfb317c70d31ceaef7de1f3138b96e3a4b41a1bec293b1104fd4bcad1cfa',
   'STANDARD', UTC_TIMESTAMP(6)),
  (3, 'sara.majeure', 'Sara Démo',
   'scrypt:32768:8:1$MAWUTJN7uT8mSDH4$eab8787293a234dc0c5294b5d7742d9d6b6d93f1ffd3a3e1873a11be173100de41572280670b075e9e78a0da97e117d4b216094aa020f56811b8d99ea85bc020',
   'MAJEURE', UTC_TIMESTAMP(6)),
  (4, 'nora.majeure', 'Nora Démo',
   'scrypt:32768:8:1$TrTcEVEeW93W7XCZ$470e91a1c03c862e9aef8f0e67e17658f33dc055e2f80e5556713618409846360dabdf57f655a900e72c9b5e116d53efffa12e401ca085d789565fa9cf814a44',
   'MAJEURE', UTC_TIMESTAMP(6));
