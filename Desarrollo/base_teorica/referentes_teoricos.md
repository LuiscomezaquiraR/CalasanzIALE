# Repositorio de referentes teóricos

Fuente de la colección `referentes_teoricos` del RAG. Cada ficha es un
concepto de un autor real, con su referencia completa y cómo se verificó.
El agente (prompt `v7`) recupera por similitud las fichas pertinentes para
cada fortaleza o área de mejora y solo puede citar las fuentes que están
aquí; ya no usa fragmentos de textos de otros estudiantes.

## Cómo agregar una ficha

1. Copiar el bloque de una ficha existente, con un identificador nuevo
   (`T` + número, sin repetir).
2. **Concepto**: explicarlo con palabras propias (paráfrasis fiel). Solo
   poner una cita literal entre comillas si se copió del documento original
   y se indica la página.
3. **Referencia**: completa, en APA 7, tal como aparece en el ejemplar
   (editorial, año de la edición que se tiene en la mano, ISBN si es libro).
4. **Cita en el plan**: la forma corta (Autor, año) que usará el agente.
   Debe ser la misma en todas las fichas del mismo documento.
5. **Verificación**: de dónde se comprobó (ejemplar físico, PDF oficial,
   registro bibliográfico) y la fecha. Una ficha sin verificación no entra
   al RAG.

Las fichas se indexan con `python scripts/indexar_referentes.py` (pendiente
de construir con `v7`). Un documento traído del colegio (por ejemplo, el
PEI o el plan de área de Lengua Castellana) puede convertirse en fichas con
el mismo formato.

---

## Fichas

### T01 · Nivel literal de lectura
- **Cita en el plan:** (MEN, 1998)
- **Concepto:** Los Lineamientos Curriculares de Lengua Castellana definen el nivel literal como la acción de "retener la letra": es la primera llave para entrar en el texto. Tiene dos variantes: la literalidad transcriptiva, en la que el lector reconoce palabras y frases con su significado de diccionario, y la literalidad en el modo de la paráfrasis, en la que el lector dice con otras palabras lo que el texto dice, lo glosa o lo resume. En esta segunda variante se activan las macrorreglas de Van Dijk: generalizar, seleccionar, omitir e integrar la información fundamental.
- **Sirve cuando:** el estudiante resume o repite el contenido del texto sin ir más allá; o cuando omite información central al resumir.
- **Relación con el marco ICFES:** afirmación 1 (nivel literal).
- **Verificación:** leído en el PDF oficial del MEN (mineducacion.gov.co, articles-339975_recurso_6.pdf), sección 5.2 "Categorías para el análisis de la comprensión lectora", páginas 74-75 del PDF. 15-oct-2026.

### T02 · Nivel inferencial de lectura
- **Cita en el plan:** (MEN, 1998)
- **Concepto:** En el nivel inferencial el lector establece relaciones y asociaciones entre los significados (de implicación, causa, tiempo, espacio, inclusión, exclusión, agrupación) e infiere lo no dicho en el acto de decir. Completa los vacíos del texto mediante deducciones y presuposiciones, lo que los Lineamientos presentan como una dimensión básica para llegar a la lectura crítica.
- **Sirve cuando:** el estudiante identifica lo que el texto da por supuesto o deja implícito; o cuando se queda en lo explícito y no relaciona partes del texto.
- **Relación con el marco ICFES:** afirmación 2 (nivel inferencial).
- **Verificación:** igual que T01, sección 5.2, nivel B, página 75 del PDF.

### T03 · Nivel crítico-intertextual de lectura
- **Cita en el plan:** (MEN, 1998)
- **Concepto:** En el nivel crítico-intertextual el lector pone en red saberes de distintas procedencias (lo intertextual), reconstruye la coherencia global del texto, identifica su tipo y reconoce los puntos de vista del enunciador y las intenciones del autor. Es el momento en que el lector se posiciona críticamente, es decir, emite juicios sobre lo leído, conjetura y evalúa lo que dice el texto y el modo como lo dice, lo que lo lleva a identificar intenciones ideológicas. Los Lineamientos aclaran que estas categorías provienen del trabajo de Jurado, Pérez Abril y Bustamante (1997) y son consistentes con los planteamientos del ICFES.
- **Sirve cuando:** el estudiante toma posición, evalúa la validez de lo que lee, reconoce la intención o el tono del autor, o relaciona el texto con otros textos; o cuando opina sin examinar cómo está construido el texto.
- **Relación con el marco ICFES:** afirmación 3 (nivel crítico).
- **Verificación:** igual que T01, sección 5.2, nivel C y nota 63, página 75 del PDF.

### T04 · Leer las líneas, entre líneas y detrás de las líneas
- **Cita en el plan:** (Cassany, 2006)
- **Concepto:** Cassany distingue tres planos de comprensión: las líneas (el significado literal), entre líneas (lo implícito, lo que se infiere) y detrás de las líneas (la ideología que subyace al texto, el propósito del autor, las razones que lo llevaron a escribir y la relación del texto con otros discursos). Comprender detrás de las líneas es lo que llama literacidad crítica.
- **Sirve cuando:** el estudiante se pregunta por qué el autor escribe lo que escribe o qué busca con su texto; o cuando no pasa de lo que el texto dice explícitamente.
- **Relación con el marco ICFES:** afirmaciones 1, 2 y 3, respectivamente.
- **Verificación:** datos bibliográficos en la página del autor (upf.edu) y en la reseña de D'Avolio (2006, *Revista Latinoamericana de Estudios del Discurso*, 6(2), 97-103, doi:10.35956/v.6.n2.2006.p.97-103), que ubica la distinción en Cassany (2006, pp. 52-62). Leído en el PDF de la reseña. 15-oct-2026.

### T05 · Ningún discurso es neutro
- **Cita en el plan:** (Cassany, 2006)
- **Concepto:** Para Cassany todo discurso está situado y muestra, de un modo u otro, una ideología; por eso comprender un texto exige ir más allá de su contenido y reconocer el punto de vista desde el que fue escrito. La lectura se entiende como una práctica social: autor y lector escriben y leen dentro de comunidades con propósitos propios.
- **Sirve cuando:** el estudiante reconoce el sesgo, el tono o los intereses detrás de un texto; o cuando toma un texto de opinión como si fuera información neutral.
- **Relación con el marco ICFES:** afirmación 3 (reconoce contenidos valorativos; reconoce estrategias discursivas).
- **Verificación:** reseña de D'Avolio (2006), que cita a Cassany (2006, p. 94): "No existe ningún discurso neutro. Todos están situados y, de un modo u otro, muestran su ideología". 15-oct-2026.

### T06 · Estrategias de lectura antes, durante y después
- **Cita en el plan:** (Solé, 1992)
- **Concepto:** Solé propone enseñar estrategias de comprensión en tres momentos: antes de leer (establecer el propósito de la lectura y activar lo que se sabe), durante la lectura (formular y verificar predicciones, hacerse preguntas, aclarar dudas) y después de leer (identificar la idea principal, resumir, formular y responder preguntas). Las estrategias se enseñan de forma explícita para que el estudiante llegue a usarlas por sí mismo.
- **Sirve cuando:** hay que diseñar actividades de lectura guiada; o cuando el estudiante lee sin propósito y no controla su propia comprensión.
- **Relación con el marco ICFES:** afirmaciones 1 y 2.
- **Verificación:** ficha bibliográfica (Graó, Barcelona, 1992, ISBN 978-84-7827-074-3, 204 pp.) en Casa del Libro Colombia; los tres momentos, en varios artículos académicos que citan la obra (fuente secundaria). Pendiente de confirmar en el ejemplar: una reseña cita una edición de 1994. 15-oct-2026.

### T07 · Liberación gradual de la responsabilidad
- **Cita en el plan:** (Pearson y Gallagher, 1983)
- **Concepto:** Pearson y Gallagher proponen que la responsabilidad de una tarea de comprensión pase gradualmente del docente al estudiante: primero el docente modela la estrategia, luego el estudiante la practica con apoyo (práctica guiada) y finalmente la aplica de forma independiente. El modelo se apoya en las ideas de Vygotsky y en el andamiaje descrito por Wood, Bruner y Ross.
- **Sirve cuando:** hay que secuenciar las semanas del plan (de lo guiado a lo autónomo); o cuando el estudiante necesita ver un modelo antes de hacer la tarea solo.
- **Relación con el marco ICFES:** transversal (organización del plan de trabajo).
- **Verificación:** registro Crossref del artículo (doi:10.1016/0361-476X(83)90019-X): *Contemporary Educational Psychology*, 8(3), 317-344, 1983; informe técnico n.º 297 del Center for the Study of Reading (IDEALS, Universidad de Illinois). Contenido según Pearson, McVee y Shanahan (2019, Emerald), fuente secundaria. 15-oct-2026.

### T08 · Estructura de un argumento: datos, conclusión y garantía
- **Cita en el plan:** (Toulmin, 2007)
- **Concepto:** Toulmin describe un argumento como una conclusión que se apoya en datos, y una garantía que explica por qué esos datos permiten llegar a esa conclusión. La garantía puede requerir un respaldo; la conclusión puede llevar un cualificador (qué tan segura es) y admitir excepciones o condiciones de refutación. Sirve para ver qué le falta a un argumento: si hay conclusión sin datos, o datos sin una razón que los conecte con la conclusión.
- **Sirve cuando:** el estudiante afirma una postura sin razones, o da un dato (por ejemplo, una experiencia) sin explicar por qué apoya su conclusión; o cuando evalúa si el autor sustenta lo que dice.
- **Relación con el marco ICFES:** afirmación 3 (establece la validez e implicaciones de un enunciado).
- **Verificación:** edición original actualizada: Cambridge University Press, 2003, doi:10.1017/CBO9780511840005 (Crossref). Edición en español: *Los usos de la argumentación*, trad. M. Morrás y V. Pineda, Península, 2007, ISBN 978-84-8307-765-8 (ficha de Planeta de Libros). Los nombres en español de los elementos son los habituales en la literatura (*data, claim, warrant, backing, qualifier, rebuttal*); pendiente de confirmar en el ejemplar de Península. 15-oct-2026.

### T09 · Qué es dar un argumento
- **Cita en el plan:** (Weston, 2006)
- **Concepto:** Weston define dar un argumento como ofrecer un conjunto de razones o de pruebas en apoyo de una conclusión; un argumento no es la simple afirmación de una opinión. Su primera regla para componer un argumento es distinguir entre premisas (las razones) y conclusión (lo que se quiere probar), y presentar las ideas en un orden natural.
- **Sirve cuando:** el estudiante opina sin dar razones, o mezcla razones y conclusión sin orden; o para diseñar actividades de escritura argumentativa.
- **Relación con el marco ICFES:** afirmación 3; Estándar de Producción textual.
- **Verificación:** leído en la edición de Ariel (10.ª ed. actualizada 2005, 1.ª impresión febrero de 2006, trad. J. F. Malem Seña, ISBN 84-344-4479-8): definición en la Introducción ("dar un argumento" significa ofrecer un conjunto de razones o de pruebas en apoyo de una conclusión) y reglas 1 y 2 del capítulo I. 15-oct-2026.

### T10 · Evitar el lenguaje emotivo
- **Cita en el plan:** (Weston, 2006)
- **Concepto:** Entre sus reglas generales, Weston pide evitar el lenguaje cuya única función es influir en las emociones y no caricaturizar al oponente: un argumento no se vuelve mejor por exagerar la posición contraria. También recomienda partir de premisas fiables y ser concreto y conciso.
- **Sirve cuando:** el estudiante identifica que un autor busca asustar o convencer con emociones en lugar de razones; o cuando el propio estudiante exagera o descalifica en vez de argumentar.
- **Relación con el marco ICFES:** afirmación 3 (reconoce las estrategias discursivas en un texto).
- **Verificación:** igual que T09, reglas 3, 4 y 5 del capítulo I. 15-oct-2026.

### T11 · Escribir es un proceso: planificar, textualizar y revisar
- **Cita en el plan:** (Flower y Hayes, 1981)
- **Concepto:** Flower y Hayes describen la escritura como un conjunto de procesos cognitivos —planificar (generar y organizar ideas, fijar metas), traducir las ideas a lenguaje escrito y revisar— que el escritor alterna y combina, en lugar de seguir una secuencia fija. La revisión no es un paso final de corrección, sino parte del proceso de pensar el texto.
- **Sirve cuando:** hay que justificar la reescritura y la autoevaluación del plan; o cuando el estudiante escribe de una sola vez, sin planificar ni revisar.
- **Relación con el marco ICFES:** transversal; Estándar de Producción textual y DBA 8.
- **Verificación:** registro Crossref: *College Composition and Communication*, 32(4), 365-387, 1981, doi:10.58680/ccc198115885. Contenido de los tres procesos según fuentes secundarias (Writing Commons y otras). 15-oct-2026.

### T12 · Los elementos del pensamiento
- **Cita en el plan:** (Paul y Elder, 2003)
- **Concepto:** Paul y Elder proponen ocho elementos presentes en todo razonamiento: el propósito, la pregunta en cuestión, la información, la interpretación e inferencia, los conceptos, los supuestos, las implicaciones y consecuencias, y los puntos de vista. Analizar un texto (o el propio pensamiento) consiste en identificar cada uno de ellos.
- **Sirve cuando:** el estudiante identifica supuestos, implicaciones o el punto de vista de un autor; o para diseñar actividades de análisis de un artículo (la guía trae una plantilla para analizar la lógica de un artículo).
- **Relación con el marco ICFES:** afirmaciones 2 y 3.
- **Verificación:** leído en el PDF oficial en español de la Fundación para el Pensamiento Crítico (criticalthinking.org, SP-ConceptsandTools.pdf), páginas 5 a 8 y 13 del PDF. 15-oct-2026.

### T13 · Los estándares intelectuales universales
- **Cita en el plan:** (Paul y Elder, 2003)
- **Concepto:** Para valorar la calidad de un razonamiento, Paul y Elder proponen estándares como la claridad, la exactitud, la precisión, la relevancia, la profundidad, la amplitud y la lógica, cada uno con preguntas para aplicarlo: ¿podría dar un ejemplo?, ¿cómo se puede verificar?, ¿qué relación tiene con el problema?
- **Sirve cuando:** hay que dar al estudiante criterios para autoevaluar su texto; o para comentar si una afirmación del estudiante o del autor es clara, verificable y relevante.
- **Relación con el marco ICFES:** afirmación 3; DBA 8 (autoevaluación).
- **Verificación:** igual que T12, páginas 10 a 12 del PDF. 15-oct-2026.

---

## Referencias (APA 7)

- Cassany, D. (2006). *Tras las líneas: Sobre la lectura contemporánea*. Anagrama. ISBN 84-339-6236-1.
- D'Avolio, C. (2006). [Reseña de *Tras las líneas*, de D. Cassany]. *Revista Latinoamericana de Estudios del Discurso, 6*(2), 97-103. https://doi.org/10.35956/v.6.n2.2006.p.97-103
- Flower, L., y Hayes, J. R. (1981). A cognitive process theory of writing. *College Composition and Communication, 32*(4), 365-387. https://doi.org/10.58680/ccc198115885
- Ministerio de Educación Nacional. (1998). *Lineamientos curriculares: Lengua castellana*. MEN.
- Paul, R., y Elder, L. (2003). *La mini-guía para el pensamiento crítico: Conceptos y herramientas*. Fundación para el Pensamiento Crítico. https://www.criticalthinking.org/resources/PDF/SP-ConceptsandTools.pdf
- Pearson, P. D., y Gallagher, M. C. (1983). The instruction of reading comprehension. *Contemporary Educational Psychology, 8*(3), 317-344. https://doi.org/10.1016/0361-476X(83)90019-X
- Solé, I. (1992). *Estrategias de lectura*. Graó. ISBN 978-84-7827-074-3.
- Toulmin, S. E. (2007). *Los usos de la argumentación* (M. Morrás y V. Pineda, Trads.). Península. (Obra original publicada en 1958). ISBN 978-84-8307-765-8.
- Weston, A. (2006). *Las claves de la argumentación* (J. F. Malem Seña, Trad.; 10.ª ed. actualizada). Ariel. ISBN 84-344-4479-8.

## Pendientes de verificación en el ejemplar físico

- Solé (1992): año de la edición disponible (hay reseñas que citan 1994).
- Toulmin (2007): nombres exactos en español de los seis elementos del modelo.
- Flower y Hayes (1981) y Pearson y Gallagher (1983): el contenido se tomó de fuentes secundarias académicas; los datos bibliográficos sí están verificados en Crossref.
