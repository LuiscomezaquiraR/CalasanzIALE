// Agrega un enlace "Regístrate aquí" debajo del formulario de inicio de
// sesión de Chainlit, para que un docente nuevo no tenga que conocer de
// antemano la URL /registro-docente.
//
// Chainlit no ofrece una opcion de configuracion para agregar enlaces a su
// pagina de login (solo a la barra del chat, con [[UI.header_links]], que no
// se muestra antes de iniciar sesion) -- este script se carga en todas las
// paginas via custom_js (.chainlit/config.toml) y solo actua cuando detecta
// que esta en /login. Como esa pagina la renderiza React despues de cargar
// el script, se reintenta por un rato hasta que el formulario ya exista en
// el DOM.
(function () {
  function agregarEnlaceRegistro() {
    if (window.location.pathname !== "/login") return true;
    if (document.getElementById("enlace-registro-docente")) return true;

    var formulario = document.querySelector("form");
    if (!formulario || !formulario.parentElement) return false;

    var contenedor = document.createElement("div");
    contenedor.style.textAlign = "center";
    contenedor.style.marginTop = "16px";

    var enlace = document.createElement("a");
    enlace.id = "enlace-registro-docente";
    enlace.href = "/registro-docente";
    enlace.textContent = "¿Eres docente y no tienes cuenta? Regístrate aquí";
    enlace.style.fontSize = "14px";
    enlace.style.textDecoration = "underline";
    enlace.style.cursor = "pointer";

    contenedor.appendChild(enlace);
    formulario.parentElement.appendChild(contenedor);
    return true;
  }

  var intentos = 0;
  var intervalo = setInterval(function () {
    intentos += 1;
    if (agregarEnlaceRegistro() || intentos > 40) {
      clearInterval(intervalo);
    }
  }, 250);
})();
