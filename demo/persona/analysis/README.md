# Έτοιμο Persona Model του συνθετικού παραδείγματος

Εδώ μπαίνουν το `mind_snapshot.json` και το `behavior_architecture.md` του επινοημένου Άρη, όπως τα έβγαλε η ανάλυση. Ένα καθαρό clone δεν έχει κλειδί LLM, οπότε το `docker compose up` τα αντιγράφει από εδώ.

Για να τα ξαναπαράγεις με δικό σου κλειδί στο `.env`:

```bash
docker compose run --rm demo-analyze run
```

Είναι η μόνη θέση στο repo όπου επιτρέπονται αρχεία με αυτά τα ονόματα. Τα πραγματικά μένουν στο `DATA_DIR`.
