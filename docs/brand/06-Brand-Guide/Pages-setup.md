# GitHub Pages assets

The current workflow publishes only the generated HTML. To add icons and the Pages sharing card, copy the contents of 04-GitHub-Pages into docs/pages/ and put pages-head.html from this folder in docs/brand/. Check that the hostname and project path are still correct.

This optional step goes after the command that creates _site/index.html and before the upload step in .github/workflows/pages.yml. It changes only the deployed copy. The offline map stays self-contained.

```yaml
      - name: Add OrbitalShadow branding to the published demo
        run: |
          cp docs/pages/* _site/
          python - <<'PY'
          from pathlib import Path
          page = Path("_site/index.html")
          html = page.read_text(encoding="utf-8")
          head = Path("docs/brand/pages-head.html").read_text(encoding="utf-8")
          assert html.count("</head>") == 1
          page.write_text(html.replace("</head>", head + "</head>"), encoding="utf-8")
          PY
```

The repository social preview is a separate manual upload. No manifest or favicon changes it. The manifest here supplies icon and display metadata only.
