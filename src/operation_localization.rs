use localwright_ui::Language;

/// Application-owned operation catalog. Source text remains the fallback so
/// adding an operation cannot silently hide or mislabel it before translation.
/// Safety and fidelity limits are translated with the conversion and OCR
/// actions where omitting them would materially change the user's decision.
pub(crate) fn translate_operation(language: Language, source: &'static str) -> &'static str {
    let translated = match source {
        "Markdown to DOCX" => ("Markdown a DOCX", "Markdown vers DOCX", "Markdown zu DOCX"),
        "Plain text to DOCX" => (
            "Texto sin formato a DOCX",
            "Texte brut vers DOCX",
            "Klartext zu DOCX",
        ),
        "DOCX body text" => (
            "Texto del cuerpo DOCX",
            "Texte du corps DOCX",
            "DOCX-Fließtext",
        ),
        "Inspect EPUB package" => (
            "Inspeccionar paquete EPUB",
            "Inspecter le paquet EPUB",
            "EPUB-Paket prüfen",
        ),
        "Extract EPUB text" => (
            "Extraer texto EPUB",
            "Extraire le texte EPUB",
            "EPUB-Text extrahieren",
        ),
        "Export EPUB text as Markdown" => (
            "Exportar texto EPUB como Markdown",
            "Exporter le texte EPUB en Markdown",
            "EPUB-Text als Markdown exportieren",
        ),
        "Markdown to EPUB" => ("Markdown a EPUB", "Markdown vers EPUB", "Markdown zu EPUB"),
        "Markdown to offline HTML" => (
            "Markdown a HTML sin conexión",
            "Markdown vers HTML hors ligne",
            "Markdown zu Offline-HTML",
        ),
        "Convert document structure" => (
            "Convertir estructura del documento",
            "Convertir la structure du document",
            "Dokumentstruktur konvertieren",
        ),
        "Read EPUB book" => ("Leer libro EPUB", "Lire un livre EPUB", "EPUB-Buch lesen"),
        "Compare text files" => (
            "Comparar archivos de texto",
            "Comparer des fichiers texte",
            "Textdateien vergleichen",
        ),
        "Convert citation records" => (
            "Convertir registros bibliográficos",
            "Convertir des références bibliographiques",
            "Literaturangaben konvertieren",
        ),
        "Validate CSL JSON bibliography" => (
            "Validar bibliografía CSL JSON",
            "Valider une bibliographie CSL JSON",
            "CSL-JSON-Bibliografie prüfen",
        ),
        "PDF information" => (
            "Información del PDF",
            "Informations PDF",
            "PDF-Informationen",
        ),
        "Render PDF page preview" => (
            "Vista previa de página PDF",
            "Aperçu d’une page PDF",
            "PDF-Seitenvorschau rendern",
        ),
        "PDF text" => ("Texto del PDF", "Texte du PDF", "PDF-Text"),
        "Compare PDFs" => ("Comparar PDF", "Comparer des PDF", "PDFs vergleichen"),
        "Compare selected PDF pages visually" => (
            "Comparar visualmente páginas PDF",
            "Comparer visuellement des pages PDF",
            "PDF-Seiten visuell vergleichen",
        ),
        "PDF page range" => (
            "Rango de páginas PDF",
            "Plage de pages PDF",
            "PDF-Seitenbereich",
        ),
        "Rotate PDF pages" => (
            "Girar páginas PDF",
            "Faire pivoter des pages PDF",
            "PDF-Seiten drehen",
        ),
        "Reorder PDF pages" => (
            "Reordenar páginas PDF",
            "Réorganiser des pages PDF",
            "PDF-Seiten neu anordnen",
        ),
        "Delete PDF pages" => (
            "Eliminar páginas PDF",
            "Supprimer des pages PDF",
            "PDF-Seiten löschen",
        ),
        "Merge PDFs" => ("Unir PDF", "Fusionner des PDF", "PDFs zusammenführen"),
        "Experimental PNG OCR" => (
            "OCR experimental de PNG",
            "OCR PNG expérimental",
            "Experimentelle PNG-OCR",
        ),
        "Searchable PDF from PNG" => (
            "PDF con búsqueda desde PNG",
            "PDF indexable depuis PNG",
            "Durchsuchbares PDF aus PNG",
        ),
        "Create searchable PDF copy" => (
            "Crear copia PDF con búsqueda",
            "Créer une copie PDF indexable",
            "Durchsuchbare PDF-Kopie erstellen",
        ),
        _ => return translate_safety_hint(language, source),
    };
    match language {
        Language::Spanish => translated.0,
        Language::French => translated.1,
        Language::German => translated.2,
        Language::English => source,
    }
}

fn translate_safety_hint(language: Language, source: &'static str) -> &'static str {
    let translated = match source {
        "Use the optional private Pandoc engine to structurally convert Markdown, HTML, DOCX, ODT, EPUB and LaTeX between supported routes. Choose a new output with the target extension. Optional JSON metadata: title, author and language. No PDF output; layout fidelity is not guaranteed. Requires a verified application-relative Pandoc engine pack." => (
            "Use el motor Pandoc privado opcional para convertir estructuralmente Markdown, HTML, DOCX, ODT, EPUB y LaTeX en las rutas compatibles. Elija una salida nueva con la extensión de destino. Metadatos JSON opcionales: título, autor e idioma. No genera PDF y no garantiza la fidelidad del diseño. Requiere un paquete Pandoc verificado junto a la aplicación.",
            "Utilisez le moteur Pandoc privé facultatif pour convertir la structure de Markdown, HTML, DOCX, ODT, EPUB et LaTeX selon les parcours pris en charge. Choisissez un nouveau fichier de sortie avec l’extension cible. Métadonnées JSON facultatives : titre, auteur et langue. Pas de sortie PDF ; la fidélité de mise en page n’est pas garantie. Un pack Pandoc vérifié à côté de l’application est requis.",
            "Verwenden Sie die optionale private Pandoc-Engine, um Markdown, HTML, DOCX, ODT, EPUB und LaTeX auf unterstützten Wegen strukturell zu konvertieren. Wählen Sie eine neue Ausgabedatei mit der Zielendung. Optionale JSON-Metadaten: Titel, Autor und Sprache. Keine PDF-Ausgabe; Layouttreue wird nicht garantiert. Ein geprüftes, anwendungsrelatives Pandoc-Paket ist erforderlich.",
        ),
        r#"Recognize text with the private English, German or French OCR pack. Optional new .txt output. Parameter JSON selects a bundled language, for example {"language":"deu"}; blank selects English."# => (
            r#"Reconozca texto con el paquete OCR privado en inglés, alemán o francés. Salida .txt nueva opcional. El parámetro JSON selecciona el idioma incluido, por ejemplo {"language":"deu"}; vacío selecciona inglés."#,
            r#"Reconnaissez le texte avec le pack OCR privé anglais, allemand ou français. Nouveau fichier .txt facultatif. Le paramètre JSON sélectionne une langue incluse, par exemple {"language":"deu"} ; vide sélectionne l’anglais."#,
            r#"Erkennen Sie Text mit dem privaten englischen, deutschen oder französischen OCR-Paket. Neue .txt-Ausgabe optional. Der JSON-Parameter wählt eine enthaltene Sprache, zum Beispiel {"language":"deu"}; leer bedeutet Englisch."#,
        ),
        r#"Create a new one-page searchable PDF. Parameter JSON may select {"language":"fra"}; bundled languages are eng, deu and fra."# => (
            r#"Ergebnisseite als neues durchsuchbares PDF erstellen. JSON-Parameter kann {"language":"fra"} wählen; enthaltene Sprachen sind eng, deu und fra."#,
            r#"Créez un nouveau PDF indexable d’une page. Le paramètre JSON peut choisir {"language":"fra"} ; les langues incluses sont eng, deu et fra."#,
            r#"Erstellen Sie ein neues durchsuchbares einseitiges PDF. Der JSON-Parameter kann {"language":"fra"} wählen; enthaltene Sprachen: eng, deu und fra."#,
        ),
        r#"Render and OCR 1–20 PDF pages with the private English, German or French OCR packs. JSON may select pages and language, for example {"pages":[2,4],"language":"deu"}; blank selects all pages in English. Creates a new raster-page PDF with a searchable text layer; annotations, forms, bookmarks and document metadata are not retained."# => (
            r#"Renderice y aplique OCR a 1–20 páginas PDF con los paquetes privados en inglés, alemán o francés. JSON puede seleccionar páginas e idioma, por ejemplo {"pages":[2,4],"language":"deu"}; vacío selecciona todas las páginas en inglés. Crea un PDF nuevo de páginas rasterizadas con texto buscable; no conserva anotaciones, formularios, marcadores ni metadatos."#,
            r#"Rendez et OCRisez 1 à 20 pages PDF avec les packs privés anglais, allemand ou français. Le JSON peut choisir les pages et la langue, par exemple {"pages":[2,4],"language":"deu"} ; vide sélectionne toutes les pages en anglais. Crée un nouveau PDF de pages rasterisées avec couche texte ; annotations, formulaires, signets et métadonnées ne sont pas conservés."#,
            r#"Rendern und OCR-verarbeiten Sie 1–20 PDF-Seiten mit privaten englischen, deutschen oder französischen Paketen. JSON kann Seiten und Sprache wählen, z. B. {"pages":[2,4],"language":"deu"}; leer bedeutet alle Seiten auf Englisch. Erstellt ein neues PDF aus Rasterseiten mit Textebene; Anmerkungen, Formulare, Lesezeichen und Metadaten bleiben nicht erhalten."#,
        ),
        _ => return source,
    };
    match language {
        Language::Spanish => translated.0,
        Language::French => translated.1,
        Language::German => translated.2,
        Language::English => source,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn document_operations_have_localized_labels_and_safe_fallbacks() {
        assert_eq!(
            translate_operation(Language::Spanish, "Convert document structure"),
            "Convertir estructura del documento"
        );
        assert_eq!(
            translate_operation(Language::French, "Create searchable PDF copy"),
            "Créer une copie PDF indexable"
        );
        assert_eq!(
            translate_operation(Language::German, "unknown future operation"),
            "unknown future operation"
        );
    }

    #[test]
    fn translated_conversion_hint_preserves_structural_and_pdf_limitations() {
        let source = document_studio::OPERATIONS
            .iter()
            .find(|operation| operation.id == "convert-document")
            .unwrap()
            .hint;
        let translated = translate_operation(Language::Spanish, source);
        assert!(translated.contains("No genera PDF"));
        assert!(translated.contains("no garantiza la fidelidad del diseño"));
    }
}
