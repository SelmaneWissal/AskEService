from pipeline.transform.cleaner import clean_html


def test_clean_html_removes_navigation_and_scripts() -> None:
    html = """
    <html>
      <head><title>Renouvellement CNI</title></head>
      <body>
        <nav>Menu principal</nav>
        <main>
          <h1>Carte nationale d'identité</h1>
          <p>Documents requis : acte de naissance et justificatif de domicile.</p>
          <script>alert('xss')</script>
        </main>
      </body>
    </html>
    """

    record = clean_html(html, url="https://example.ma/cni")

    assert record["title"] == "Renouvellement CNI"
    assert record["url"] == "https://example.ma/cni"
    assert "acte de naissance" in record["text"]
    assert "Menu principal" not in record["text"]
    assert "alert" not in record["text"]


def test_clean_html_normalizes_whitespace() -> None:
    html = "<html><body><main><p>Texte    avec\n\nplusieurs espaces.</p></main></body></html>"

    record = clean_html(html)

    assert record["text"] == "Texte avec plusieurs espaces."
