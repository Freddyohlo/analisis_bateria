package com.empresa.lectorbateria;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Lee la serie y la vida util de la bateria PowerPrecision+ y las envia al
 * panel. Prueba tres fuentes porque el metodo disponible depende del modelo:
 * MX Battery Manager, los extras del intent de bateria y BatteryManager.
 */
public class MainActivity extends Activity {

    private static final String MX_QUERY = "com.symbol.mxmf.cmd.query";

    private SharedPreferences prefs;
    private TextView tvConfig;
    private TextView tvSerie;
    private TextView tvVida;
    private TextView tvCapacidad;
    private TextView tvCiclos;
    private TextView tvEstado;
    private TextView tvDiag;
    private Button btnLeer;
    private Button btnEnviar;
    private Button btnTerminar;

    private final Map<String, String> datos = new LinkedHashMap<String, String>();
    private String serie;
    private String vida;
    private String capacidad;
    private String acumulada;
    private String parte;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences("lector", MODE_PRIVATE);
        setContentView(construirPantalla());
        refrescarConfig();
        leer();
        if (servidor() == null) {
            estado("Falta configurar el servidor. Toca Configurar servidor.", true);
            new Handler(Looper.getMainLooper()).postDelayed(new Runnable() {
                public void run() { dialogoConfig(); }
            }, 500);
        }
    }

    // ------------------------------------------------------------------
    // pantalla
    // ------------------------------------------------------------------
    private View construirPantalla() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#eef1f4"));

        LinearLayout barra = new LinearLayout(this);
        barra.setOrientation(LinearLayout.VERTICAL);
        barra.setBackgroundColor(Color.parseColor("#16222e"));
        barra.setPadding(dp(14), dp(10), dp(14), dp(10));
        TextView titulo = new TextView(this);
        titulo.setText("Lector de bateria");
        titulo.setTextColor(Color.WHITE);
        titulo.setTextSize(TypedValue.COMPLEX_UNIT_SP, 19);
        titulo.setTypeface(Typeface.DEFAULT_BOLD);
        barra.addView(titulo);

        tvConfig = new TextView(this);
        tvConfig.setTextColor(Color.parseColor("#9fb4c8"));
        tvConfig.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        tvConfig.setPadding(0, dp(2), 0, 0);
        barra.addView(tvConfig);
        root.addView(barra);

        ScrollView scroll = new ScrollView(this);
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(14), dp(14), dp(14), dp(24));

        col.addView(tarjeta("SERIE", tvSerie = valor()));
        col.addView(tarjeta("VIDA UTIL", tvVida = valor()));
        col.addView(tarjeta("CAPACIDAD", tvCapacidad = valor()));
        col.addView(tarjeta("CICLOS EQ.", tvCiclos = valor()));

        btnLeer = boton("Leer bateria", true);
        btnLeer.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { leer(); }
        });
        col.addView(btnLeer);

        btnEnviar = boton("Enviar al panel", false);
        btnEnviar.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { enviar(); }
        });
        col.addView(btnEnviar);

        btnTerminar = boton("Terminar analisis", false);
        btnTerminar.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { terminar(); }
        });
        col.addView(btnTerminar);

        tvEstado = new TextView(this);
        tvEstado.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        tvEstado.setPadding(0, dp(10), 0, dp(6));
        col.addView(tvEstado);

        Button btnConfig = boton("Configurar servidor", false);
        btnConfig.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { dialogoConfig(); }
        });
        col.addView(btnConfig);

        Button btnCompartir = boton("Compartir diagnostico", false);
        btnCompartir.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { compartir(); }
        });
        col.addView(btnCompartir);

        TextView tDiag = new TextView(this);
        tDiag.setText("Datos leidos del equipo");
        tDiag.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        tDiag.setTextColor(Color.parseColor("#667585"));
        tDiag.setPadding(0, dp(18), 0, dp(4));
        col.addView(tDiag);

        tvDiag = new TextView(this);
        tvDiag.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        tvDiag.setTextColor(Color.parseColor("#3b4a59"));
        tvDiag.setTypeface(Typeface.MONOSPACE);
        tvDiag.setTextIsSelectable(true);
        col.addView(tvDiag);

        scroll.addView(col);
        root.addView(scroll);
        return root;
    }

    private TextView valor() {
        TextView t = new TextView(this);
        t.setText("—");
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, 24);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setTextColor(Color.parseColor("#1c2530"));
        return t;
    }

    private View tarjeta(String etiqueta, TextView valor) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackgroundColor(Color.WHITE);
        card.setPadding(dp(14), dp(10), dp(14), dp(10));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, 0, 0, dp(8));
        card.setLayoutParams(lp);

        TextView lbl = new TextView(this);
        lbl.setText(etiqueta);
        lbl.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        lbl.setTextColor(Color.parseColor("#667585"));
        card.addView(lbl);
        card.addView(valor);
        return card;
    }

    private Button boton(String texto, boolean primario) {
        Button b = new Button(this);
        b.setText(texto);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        b.setAllCaps(false);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(56));
        lp.setMargins(0, dp(6), 0, 0);
        b.setLayoutParams(lp);
        if (primario) {
            b.setBackgroundColor(Color.parseColor("#12629b"));
            b.setTextColor(Color.WHITE);
        } else {
            b.setBackgroundColor(Color.WHITE);
            b.setTextColor(Color.parseColor("#12629b"));
        }
        return b;
    }

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density);
    }

    // ------------------------------------------------------------------
    // lectura de la bateria
    // ------------------------------------------------------------------
    private void leer() {
        datos.clear();
        serie = null; vida = null; capacidad = null; acumulada = null; parte = null;

        leerIntentBateria();
        leerBatteryManager();
        aplicarDatos();
        consultarMx();
    }

    private void leerIntentBateria() {
        try {
            Intent b = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if (b == null) return;
            Bundle extras = b.getExtras();
            if (extras == null) return;
            for (String clave : extras.keySet()) {
                Object v = extras.get(clave);
                datos.put("intent:" + clave, String.valueOf(v));
            }
        } catch (Throwable t) {
            datos.put("error_intent", String.valueOf(t));
        }
    }

    private void leerBatteryManager() {
        try {
            BatteryManager bm = (BatteryManager) getSystemService(BATTERY_SERVICE);
            if (bm == null) return;
            int[] props = {
                    BatteryManager.BATTERY_PROPERTY_CAPACITY,
                    BatteryManager.BATTERY_PROPERTY_CHARGE_COUNTER,
                    BatteryManager.BATTERY_PROPERTY_CURRENT_NOW,
                    BatteryManager.BATTERY_PROPERTY_CURRENT_AVERAGE,
                    BatteryManager.BATTERY_PROPERTY_ENERGY_COUNTER
            };
            for (int p : props) {
                try {
                    datos.put("batteryManager:prop" + p, String.valueOf(bm.getIntProperty(p)));
                } catch (Throwable ignored) {
                }
            }
        } catch (Throwable t) {
            datos.put("error_batteryManager", String.valueOf(t));
        }
    }

    private void consultarMx() {
        final BroadcastReceiver receptor = new BroadcastReceiver() {
            @Override
            public void onReceive(Context context, Intent intent) {
                String mx = intent.getStringExtra("mx");
                if (mx == null) mx = intent.getStringExtra("mxdata");
                if (mx != null) {
                    datos.put("mx_respuesta", mx);
                    parsearMx(mx);
                    aplicarDatos();
                    estado("Datos de MX leidos", false);
                }
            }
        };

        IntentFilter filtro = new IntentFilter();
        filtro.addAction(MX_QUERY);
        filtro.addAction(MX_QUERY + ".result");
        filtro.addAction("com.symbol.mxmf.cmd.query.result");
        try {
            registerReceiver(receptor, filtro);
        } catch (Throwable t) {
            datos.put("error_registro_mx", String.valueOf(t));
            return;
        }

        String xml = "<wap-provisioningdoc>"
                + "<characteristic type=\"Battery\" version=\"4.2\">"
                + "<parm name=\"BatterySerialNumber\"/>"
                + "<parm name=\"BatteryPartNumber\"/>"
                + "<parm name=\"BatteryHealth\"/>"
                + "<parm name=\"BatteryHealthPercentage\"/>"
                + "<parm name=\"BatteryCapacity\"/>"
                + "<parm name=\"BatteryPresentCapacity\"/>"
                + "<parm name=\"BatteryCumulativeCharge\"/>"
                + "<parm name=\"BatteryDecommissionStatus\"/>"
                + "<parm name=\"BatteryManufactureDate\"/>"
                + "</characteristic></wap-provisioningdoc>";

        try {
            Intent q = new Intent(MX_QUERY);
            q.putExtra("mx", xml);
            sendBroadcast(q);
            datos.put("mx_enviado", "si");
        } catch (Throwable t) {
            datos.put("error_envio_mx", String.valueOf(t));
        }

        new Handler(Looper.getMainLooper()).postDelayed(new Runnable() {
            public void run() {
                try {
                    unregisterReceiver(receptor);
                } catch (Throwable ignored) {
                }
            }
        }, 4000);
    }

    private void parsearMx(String xml) {
        Pattern p = Pattern.compile("<parm\\s+name=\"([^\"]+)\"[^>]*>([^<]*)</parm>",
                Pattern.CASE_INSENSITIVE);
        Matcher m = p.matcher(xml);
        while (m.find()) {
            datos.put("mx:" + m.group(1), m.group(2).trim());
        }
    }

    private void aplicarDatos() {
        serie = buscar("serial");
        parte = buscar("partnumber");
        capacidad = buscar("presentcapacity");
        if (capacidad == null) capacidad = buscar("capacity");
        acumulada = buscar("cumulativecharge");
        if (acumulada == null) acumulada = buscar("totalcumulative");

        vida = buscar("healthpercentage");
        if (vida == null) vida = buscar("health", "percent");
        if (vida == null) vida = buscar("stateofhealth");
        if (vida == null) {
            String wear = buscar("wear");
            if (wear != null) {
                try {
                    vida = String.valueOf(Math.round(100 - Double.parseDouble(wear)));
                } catch (Exception ignored) {
                }
            }
        }

        tvSerie.setText(serie != null ? serie : "—");
        tvVida.setText(vida != null ? vida + " %" : "—");
        tvCapacidad.setText(capacidad != null ? capacidad + " mAh" : "—");

        Double cap = numero(capacidad);
        Double acum = numero(acumulada);
        if (cap != null && acum != null && cap > 0) {
            tvCiclos.setText(String.valueOf(Math.round(acum / cap * 10) / 10.0));
        } else {
            tvCiclos.setText("—");
        }

        StringBuilder sb = new StringBuilder();
        for (Map.Entry<String, String> e : datos.entrySet()) {
            sb.append(e.getKey()).append(" = ").append(e.getValue()).append('\n');
        }
        tvDiag.setText(sb.toString());
    }

    /** Busca el primer dato cuya clave contenga todas las palabras pedidas. */
    private String buscar(String... palabras) {
        for (Map.Entry<String, String> e : datos.entrySet()) {
            String clave = e.getKey().toLowerCase(Locale.US);
            boolean todas = true;
            for (String p : palabras) {
                if (!clave.contains(p)) { todas = false; break; }
            }
            if (todas && e.getValue() != null && e.getValue().length() > 0) {
                return e.getValue();
            }
        }
        return null;
    }

    private Double numero(String valor) {
        if (valor == null) return null;
        try {
            return Double.parseDouble(valor.replaceAll("[^0-9.,-]", "").replace(",", "."));
        } catch (Exception e) {
            return null;
        }
    }

    // ------------------------------------------------------------------
    // envio al panel
    // ------------------------------------------------------------------
    private void enviar() {
        final String base = servidor();
        final String sesion = prefs.getString("sesion", "");
        if (base == null) {
            estado("Falta la URL del panel. Configurala ahora.", true);
            dialogoConfig();
            return;
        }
        if (sesion.length() == 0) {
            estado("Falta el numero de analisis. Toca Crear analisis.", true);
            dialogoConfig();
            return;
        }
        if (serie == null) {
            estado("No se pudo leer la serie de la bateria. Mira el diagnostico.", true);
            return;
        }
        if (vida == null) {
            new AlertDialog.Builder(this)
                    .setTitle("La bateria no reporta datos")
                    .setMessage("No se pudo leer la vida util.\n\nSe puede registrar igual, "
                            + "como SIN DATOS, para que cuente en la lista de compra.\n\n¿Registrar?")
                    .setPositiveButton("Registrar sin datos",
                            new android.content.DialogInterface.OnClickListener() {
                                public void onClick(android.content.DialogInterface d, int w) {
                                    enviarAhora();
                                }
                            })
                    .setNegativeButton("Cancelar", null)
                    .show();
            return;
        }
        enviarAhora();
    }

    private void enviarAhora() {
        final String base = servidor();
        final String sesion = prefs.getString("sesion", "");
        btnEnviar.setEnabled(false);
        estado("Enviando…", false);

        new Thread(new Runnable() {
            public void run() {
                try {
                    JSONObject cuerpo = new JSONObject();
                    cuerpo.put("serial", serie);
                    if (numero(vida) != null) cuerpo.put("health_pct", numero(vida));
                    if (parte != null) cuerpo.put("part_number", parte);
                    if (numero(capacidad) != null) cuerpo.put("capacity_mah", numero(capacidad));
                    if (numero(acumulada) != null) cuerpo.put("cumulative_charge_mah", numero(acumulada));
                    cuerpo.put("device_serial", Build.MODEL);

                    String resp = http("POST", base + "/api/sesiones/" + sesion + "/mediciones",
                            cuerpo.toString());
                    JSONObject o = new JSONObject(resp);
                    final int total = o.optInt("mediciones", 0);
                    runOnUiThread(new Runnable() {
                        public void run() {
                            String aviso = (vida == null) ? "Guardado SIN DATOS. Van " : "Guardado. Van ";
                            estado(aviso + total + " baterias en este analisis.", false);
                            btnEnviar.setEnabled(true);
                        }
                    });
                } catch (final Exception e) {
                    runOnUiThread(new Runnable() {
                        public void run() {
                            estado("Error al enviar: " + e.getMessage(), true);
                            btnEnviar.setEnabled(true);
                        }
                    });
                }
            }
        }).start();
    }

    private void terminar() {
        final String base = servidor();
        final String sesion = prefs.getString("sesion", "");
        if (base == null || sesion.length() == 0) {
            dialogoConfig();
            return;
        }
        btnTerminar.setEnabled(false);
        estado("Cerrando analisis…", false);

        new Thread(new Runnable() {
            public void run() {
                try {
                    String resp = http("POST", base + "/api/sesiones/" + sesion + "/cerrar", null);
                    final JSONObject o = new JSONObject(resp);
                    final JSONObject resumen = o.optJSONObject("resumen");
                    runOnUiThread(new Runnable() {
                        public void run() {
                            btnTerminar.setEnabled(true);
                            mostrarCierre(o.optString("mensaje", "El analisis esta listo"), resumen);
                        }
                    });
                } catch (final Exception e) {
                    runOnUiThread(new Runnable() {
                        public void run() {
                            btnTerminar.setEnabled(true);
                            estado("Error al cerrar: " + e.getMessage(), true);
                        }
                    });
                }
            }
        }).start();
    }

    private void mostrarCierre(String mensaje, JSONObject resumen) {
        int distintas = resumen != null ? resumen.optInt("distintas", 0) : 0;
        int cambiar = resumen != null ? resumen.optInt("cambiar", 0) : 0;
        String detalle = "Se midieron " + distintas + " baterias.\n"
                + "Para cambiar: " + cambiar + ".\n\n¿Seguir midiendo o cerrar?";

        new AlertDialog.Builder(this)
                .setTitle(mensaje)
                .setMessage(detalle)
                .setPositiveButton("Seguir", new android.content.DialogInterface.OnClickListener() {
                    public void onClick(android.content.DialogInterface d, int w) {
                        seguir();
                    }
                })
                .setNegativeButton("Cerrar", new android.content.DialogInterface.OnClickListener() {
                    public void onClick(android.content.DialogInterface d, int w) {
                        estado("Analisis cerrado.", false);
                        finish();
                    }
                })
                .setCancelable(false)
                .show();
    }

    private void seguir() {
        final String base = servidor();
        final String sesion = prefs.getString("sesion", "");
        if (base == null || sesion.length() == 0) return;
        new Thread(new Runnable() {
            public void run() {
                try {
                    http("POST", base + "/api/sesiones/" + sesion + "/seguir", null);
                    runOnUiThread(new Runnable() {
                        public void run() {
                            estado("Analisis reabierto. Podes seguir cargando.", false);
                            leer();
                        }
                    });
                } catch (final Exception e) {
                    runOnUiThread(new Runnable() {
                        public void run() { estado("Error: " + e.getMessage(), true); }
                    });
                }
            }
        }).start();
    }

    // ------------------------------------------------------------------
    // configuracion
    // ------------------------------------------------------------------
    private String servidor() {
        String s = prefs.getString("servidor", "");
        if (s.length() == 0) return null;
        while (s.endsWith("/")) s = s.substring(0, s.length() - 1);
        return s;
    }

    private void refrescarConfig() {
        String base = servidor();
        String sesion = prefs.getString("sesion", "");
        if (base == null) {
            tvConfig.setText("Sin servidor configurado · toca Configurar");
        } else {
            tvConfig.setText(base + "  ·  analisis #" + (sesion.length() > 0 ? sesion : "—"));
        }
    }

    private void dialogoConfig() {
        LinearLayout caja = new LinearLayout(this);
        caja.setOrientation(LinearLayout.VERTICAL);
        caja.setPadding(dp(18), dp(8), dp(18), dp(8));

        TextView l1 = new TextView(this);
        l1.setText("URL del panel (ej: http://192.168.0.10:8000)");
        l1.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        caja.addView(l1);

        final EditText etUrl = new EditText(this);
        etUrl.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        etUrl.setText(prefs.getString("servidor", ""));
        caja.addView(etUrl);

        TextView l2 = new TextView(this);
        l2.setText("Numero de analisis");
        l2.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        l2.setPadding(0, dp(12), 0, 0);
        caja.addView(l2);

        final EditText etSesion = new EditText(this);
        etSesion.setInputType(InputType.TYPE_CLASS_NUMBER);
        etSesion.setText(prefs.getString("sesion", ""));
        caja.addView(etSesion);

        final TextView salida = new TextView(this);
        salida.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        salida.setPadding(0, dp(12), 0, 0);
        caja.addView(salida);

        Button probar = new Button(this);
        probar.setText("Probar conexion");
        probar.setAllCaps(false);
        caja.addView(probar);
        probar.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                salida.setTextColor(Color.parseColor("#667585"));
                salida.setText("Probando…");
                probarConexion(etUrl.getText().toString().trim(), salida);
            }
        });

        final AlertDialog dlg = new AlertDialog.Builder(this)
                .setTitle("Configuracion")
                .setView(caja)
                .setPositiveButton("Guardar", null)
                .setNegativeButton("Cancelar", null)
                .setNeutralButton("Crear analisis", null)
                .create();

        dlg.setOnShowListener(new android.content.DialogInterface.OnShowListener() {
            public void onShow(android.content.DialogInterface d) {
                dlg.getButton(AlertDialog.BUTTON_POSITIVE)
                        .setOnClickListener(new View.OnClickListener() {
                            public void onClick(View v) {
                                prefs.edit()
                                        .putString("servidor", etUrl.getText().toString().trim())
                                        .putString("sesion", etSesion.getText().toString().trim())
                                        .apply();
                                refrescarConfig();
                                estado("Configuracion guardada", false);
                                dlg.dismiss();
                            }
                        });
                dlg.getButton(AlertDialog.BUTTON_NEUTRAL)
                        .setOnClickListener(new View.OnClickListener() {
                            public void onClick(View v) {
                                crearSesion(etUrl.getText().toString().trim(), etSesion);
                            }
                        });
            }
        });
        dlg.show();
    }

    private void probarConexion(final String base, final TextView salida) {
        if (base.length() == 0) {
            salida.setTextColor(Color.parseColor("#c0392b"));
            salida.setText("Escribi primero la URL.");
            return;
        }
        final String url = base.endsWith("/") ? base.substring(0, base.length() - 1) : base;
        new Thread(new Runnable() {
            public void run() {
                try {
                    String resp = http("GET", url + "/api/baterias", null);
                    final int n = new org.json.JSONArray(resp).length();
                    runOnUiThread(new Runnable() {
                        public void run() {
                            salida.setTextColor(Color.parseColor("#1e8e4e"));
                            salida.setText("Conectado. El panel tiene " + n + " baterias.");
                        }
                    });
                } catch (final Exception e) {
                    runOnUiThread(new Runnable() {
                        public void run() {
                            salida.setTextColor(Color.parseColor("#c0392b"));
                            salida.setText("No conecta: " + e.getMessage());
                        }
                    });
                }
            }
        }).start();
    }

    private void crearSesion(final String base, final EditText etSesion) {
        if (base.length() == 0) {
            estado("Escribi primero la URL del panel", true);
            return;
        }
        final String url = base.endsWith("/") ? base.substring(0, base.length() - 1) : base;
        prefs.edit().putString("servidor", url).apply();
        refrescarConfig();
        estado("Creando analisis…", false);
        new Thread(new Runnable() {
            public void run() {
                try {
                    JSONObject cuerpo = new JSONObject();
                    cuerpo.put("name", "Estacion " + Build.MODEL);
                    cuerpo.put("station", Build.MODEL);
                    String resp = http("POST", url + "/api/sesiones", cuerpo.toString());
                    final int id = new JSONObject(resp).getJSONObject("sesion").getInt("id");
                    runOnUiThread(new Runnable() {
                        public void run() {
                            etSesion.setText(String.valueOf(id));
                            prefs.edit().putString("servidor", url)
                                    .putString("sesion", String.valueOf(id)).apply();
                            refrescarConfig();
                            estado("Analisis #" + id + " creado", false);
                        }
                    });
                } catch (final Exception e) {
                    runOnUiThread(new Runnable() {
                        public void run() { estado("No se pudo crear: " + e.getMessage(), true); }
                    });
                }
            }
        }).start();
    }

    // ------------------------------------------------------------------
    // utilidades
    // ------------------------------------------------------------------
    private String http(String metodo, String urlStr, String cuerpo) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(urlStr).openConnection();
        c.setRequestMethod(metodo);
        c.setConnectTimeout(8000);
        c.setReadTimeout(10000);
        c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        c.setRequestProperty("Accept", "application/json");
        if (cuerpo != null) {
            c.setDoOutput(true);
            OutputStream os = c.getOutputStream();
            os.write(cuerpo.getBytes("UTF-8"));
            os.close();
        }
        int code = c.getResponseCode();
        InputStream is = (code >= 200 && code < 300) ? c.getInputStream() : c.getErrorStream();
        StringBuilder sb = new StringBuilder();
        if (is != null) {
            BufferedReader br = new BufferedReader(new InputStreamReader(is, "UTF-8"));
            String linea;
            while ((linea = br.readLine()) != null) sb.append(linea);
            br.close();
        }
        c.disconnect();
        if (code < 200 || code >= 300) throw new Exception("HTTP " + code + " " + sb);
        return sb.toString();
    }

    private void estado(String texto, boolean error) {
        tvEstado.setText(texto);
        tvEstado.setTextColor(error ? Color.parseColor("#c0392b") : Color.parseColor("#1e8e4e"));
    }

    private void compartir() {
        StringBuilder sb = new StringBuilder();
        sb.append("Lector de bateria — diagnostico\n");
        sb.append("Equipo: ").append(Build.MANUFACTURER).append(' ').append(Build.MODEL)
                .append(" · Android ").append(Build.VERSION.RELEASE)
                .append(" (API ").append(Build.VERSION.SDK_INT).append(")\n\n");
        for (Map.Entry<String, String> e : datos.entrySet()) {
            sb.append(e.getKey()).append(" = ").append(e.getValue()).append('\n');
        }
        Intent send = new Intent(Intent.ACTION_SEND);
        send.setType("text/plain");
        send.putExtra(Intent.EXTRA_TEXT, sb.toString());
        startActivity(Intent.createChooser(send, "Compartir diagnostico"));
    }
}
