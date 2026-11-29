INSERT INTO projects (id, slug, name, repository_url, default_branch, enabled)
VALUES
    ('00000000-0000-4000-8000-000000000001', 'mpa', 'M_P_A', 'https://github.com/mohamedazooz/M_P_A.git', 'main', TRUE),
    ('00000000-0000-4000-8000-000000000002', 'solana-hft', 'Solana HFT', 'https://github.com/mohamedazooz/SOLANA-HFT.git', 'main', TRUE),
    ('00000000-0000-4000-8000-000000000003', 'intiligence-mcp', 'Intiligence MCP', 'https://github.com/mohamedazooz/intiligence-mcp.git', 'main', TRUE)
ON CONFLICT (slug) DO NOTHING;
