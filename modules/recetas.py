import math
import streamlit as st
import pandas as pd
from utils import get_supabase_client

supabase = get_supabase_client()

NOMBRE_RUBRO_PACKAGING = "Empaque y Descartables"


# ---------------------------------------------------------
# FUNCIÓN AUXILIAR DE CÁLCULO DE PRECIO
# ---------------------------------------------------------
def calcular_precio_sugerido(costo_receta: float) -> float:
    """
    Calcula el precio de venta sugerido aplicando:
    1. Margen del 100% sobre el costo (Costo * 2).
    2. Redondeo hacia arriba al siguiente múltiplo de 100.
    """
    if costo_receta <= 0:
        return 0.0

    precio_base = costo_receta * 2.0
    precio_redondeado = math.ceil(precio_base / 100.0) * 100
    return float(precio_redondeado)


def _render_config_costo_operativo() -> float:
    """
    Lee y persiste en Supabase los parámetros provisorios del Costo Operativo por Minuto (CIF)
    para que no se pierdan al cerrar o reiniciar la aplicación.
    """
    if "cif_loaded" not in st.session_state:
        st.session_state.cif_id = None
        st.session_state.cif_gastos_mensuales = 0.0
        st.session_state.cif_unidad_tiempo = "Horas"
        st.session_state.cif_tiempo_periodo = 160.0

        try:
            res_cif = (
                supabase.table("configuracion_cif")
                .select("*")
                .order("id")
                .limit(1)
                .execute()
            )
            filas_cif = res_cif.data or []
            if filas_cif:
                fila = filas_cif[0]
                st.session_state.cif_id = fila["id"]
                st.session_state.cif_gastos_mensuales = float(fila.get("gastos_mensuales") or 0.0)
                unidad_bd = fila.get("unidad_tiempo") or "Horas"
                st.session_state.cif_unidad_tiempo = unidad_bd if unidad_bd in ["Horas", "Minutos"] else "Horas"
                st.session_state.cif_tiempo_periodo = float(fila.get("tiempo_periodo") or 0.0)
        except Exception as e:
            st.warning(f"No se pudo cargar la configuración CIF desde Supabase: {e}")

        st.session_state.cif_loaded = True

    minutos_actuales = (
        st.session_state.cif_tiempo_periodo * 60.0
        if st.session_state.cif_unidad_tiempo == "Horas"
        else st.session_state.cif_tiempo_periodo
    )
    costo_por_minuto = (
        (st.session_state.cif_gastos_mensuales / minutos_actuales)
        if minutos_actuales > 0
        else 0.0
    )

    with st.expander(
        f"⚙️ Costo Operativo por Minuto (CIF Provisorio): **${costo_por_minuto:,.2f} / min**",
        expanded=False
    ):
        st.caption(
            "Carga provisoria persistida en Supabase: suma gastos como luz, gas, agua, alquiler o sueldos "
            "y divídelos por el tiempo total de producción del período."
        )
        c1, c2, c3 = st.columns([2, 1.2, 1.8])
        gastos_input = c1.number_input(
            "Gastos Operativos del Período ($)",
            min_value=0.0,
            step=10000.0,
            format="%.2f",
            value=float(st.session_state.cif_gastos_mensuales),
            key="input_cif_gastos"
        )
        unidad_input = c2.selectbox(
            "Unidad de Tiempo",
            options=["Horas", "Minutos"],
            index=0 if st.session_state.cif_unidad_tiempo == "Horas" else 1,
            key="sb_cif_unidad"
        )
        tiempo_input = c3.number_input(
            f"Tiempo de Producción ({unidad_input})",
            min_value=0.0,
            step=10.0,
            format="%.2f",
            value=float(st.session_state.cif_tiempo_periodo),
            key="input_cif_tiempo"
        )

        minutos_preview = tiempo_input * 60.0 if unidad_input == "Horas" else tiempo_input
        costo_min_preview = (gastos_input / minutos_preview) if minutos_preview > 0 else 0.0

        m1, m2, m3 = st.columns(3)
        m1.metric("Minutos Totales del Período", f"{minutos_preview:,.0f} min")
        m2.metric("Costo por Minuto", f"${costo_min_preview:,.2f}")
        m3.metric("Costo por Hora (60 min)", f"${costo_min_preview * 60:,.2f}")

        if st.button("💾 Guardar CIF en Supabase", use_container_width=True, key="btn_save_cif"):
            try:
                payload = {
                    "gastos_mensuales": float(gastos_input),
                    "unidad_tiempo": unidad_input,
                    "tiempo_periodo": float(tiempo_input),
                    "updated_at": "now()"
                }
                if st.session_state.cif_id is not None:
                    supabase.table("configuracion_cif").update(payload).eq("id", st.session_state.cif_id).execute()
                else:
                    ins_res = supabase.table("configuracion_cif").insert(payload).execute()
                    if ins_res.data:
                        st.session_state.cif_id = ins_res.data[0]["id"]

                st.session_state.cif_gastos_mensuales = float(gastos_input)
                st.session_state.cif_unidad_tiempo = unidad_input
                st.session_state.cif_tiempo_periodo = float(tiempo_input)
                st.success("✅ Configuración CIF guardada.")
                st.rerun()
            except Exception as e:
                st.error(f"Error al guardar CIF: {e}")

    return float(costo_por_minuto)


def show_modulo_recetas():
    st.header("🧾 Recetario y Producción")

    costo_por_minuto = _render_config_costo_operativo()

    tab_catalogo, tab_nueva, tab_editar, tab_producir = st.tabs([
        "📖 Catálogo de Recetas",
        "➕ Crear Receta",
        "✏️ Editar Receta",
        "👨‍🍳 Registrar Producción"
    ])

    # ---------------------------------------------------------
    # 1. VER RECETAS Y SUS COSTOS
    # ---------------------------------------------------------
    with tab_catalogo:
        st.subheader("Recetas Guardadas")
        try:
            res_recetas = (
                supabase.table("recetas")
                .select("*, receta_detalles(*, insumos(*))")
                .order("nombre")
                .execute()
            )
            recetas = res_recetas.data or []

            if recetas:
                for r in recetas:
                    costo_ingredientes = 0.0
                    costo_packaging = 0.0
                    detalles_list = []

                    for d in r.get("receta_detalles", []):
                        ins = d.get("insumos")
                        if ins:
                            cant = float(d["cantidad"])
                            costo_u = float(ins["costo_unidad"] or 0)
                            subtotal = cant * costo_u
                            rubro_ins = ins.get("rubro", "")

                            is_pkg = rubro_ins == NOMBRE_RUBRO_PACKAGING
                            if is_pkg:
                                costo_packaging += subtotal
                            else:
                                costo_ingredientes += subtotal

                            detalles_list.append({
                                "Tipo": "📦 Packaging" if is_pkg else "🥣 Ingrediente",
                                "Insumo": ins["nombre"],
                                "Rubro": rubro_ins or "Sin Rubro",
                                "Cantidad": cant,
                                "Unidad": ins["unidad_medida"],
                                "Costo Unit. ($)": costo_u,
                                "Subtotal ($)": subtotal
                            })

                    tiempo_min = float(r.get("tiempo_preparacion_min") or 0)
                    costo_operativo = tiempo_min * costo_por_minuto
                    costo_total = costo_ingredientes + costo_packaging + costo_operativo
                    rendimiento = r["rendimiento_porciones"] or 1

                    with st.expander(
                        f"🎂 {r['nombre']} — Costo Total: ${costo_total:,.2f} | Rendimiento: {rendimiento} porciones"
                    ):
                        c_m1, c_m2, c_m3, c_m4, c_m5 = st.columns(5)
                        c_m1.metric("Ingredientes", f"${costo_ingredientes:,.2f}")
                        c_m2.metric("Packaging", f"${costo_packaging:,.2f}")
                        c_m3.metric("Costo Operativo (CIF)", f"${costo_operativo:,.2f}")
                        c_m4.metric("Costo Total Lote", f"${costo_total:,.2f}")

                        precio_sug = calcular_precio_sugerido(costo_total)
                        c_m5.metric("Precio Venta Sugerido", f"${precio_sug:,.2f}")

                        if r.get("descripcion"):
                            st.markdown(f"**Preparación:** {r['descripcion']}")
                        st.markdown(
                            f"⏱️ **Tiempo estimado:** {int(tiempo_min)} minutos "
                            f"*(${costo_por_minuto:,.2f}/min)*"
                        )

                        if detalles_list:
                            df_det = pd.DataFrame(detalles_list)
                            st.dataframe(
                                df_det,
                                column_config={
                                    "Costo Unit. ($)": st.column_config.NumberColumn(format="$%.2f"),
                                    "Subtotal ($)": st.column_config.NumberColumn(format="$%.2f")
                                },
                                use_container_width=True,
                                hide_index=True
                            )

                        if st.button(f"🗑️ Eliminar Receta '{r['nombre']}'", key=f"del_{r['id']}"):
                            supabase.table("recetas").delete().eq("id", r["id"]).execute()
                            st.success("Receta eliminada.")
                            st.rerun()
            else:
                st.info("No hay recetas registradas todavía.")
        except Exception as e:
            st.error(f"Error al cargar recetas: {e}")

    # ---------------------------------------------------------
    # 2. CREAR NUEVA RECETA
    # ---------------------------------------------------------
    with tab_nueva:
        st.subheader("➕ Diseñar Receta")

        res_ins = supabase.table("insumos").select("*").order("nombre").execute()
        insumos = res_ins.data or []

        if not insumos:
            st.warning("⚠️ Debes cargar insumos en el inventario antes de armar recetas.")
        else:
            insumos_comestibles = {
                i["nombre"]: i for i in insumos if i.get("rubro") != NOMBRE_RUBRO_PACKAGING
            }
            insumos_packaging = {
                i["nombre"]: i for i in insumos if i.get("rubro") == NOMBRE_RUBRO_PACKAGING
            }

            if "borrador_ingredientes" not in st.session_state:
                st.session_state.borrador_ingredientes = []
            if "borrador_packaging" not in st.session_state:
                st.session_state.borrador_packaging = []
            if "edit_borrador_ing_idx" not in st.session_state:
                st.session_state.edit_borrador_ing_idx = None
            if "edit_borrador_pkg_idx" not in st.session_state:
                st.session_state.edit_borrador_pkg_idx = None

            c1, c2, c3 = st.columns([3, 1, 1])
            r_nombre = c1.text_input("Nombre de la Receta / Producto *", placeholder="Ej. Torta Pasta Frola", key="new_r_nombre")
            r_rendimiento = c2.number_input("Porciones / Rendimiento por Lote", min_value=1, value=1, key="new_r_rend")
            r_tiempo = c3.number_input("Tiempo (Mins)", min_value=0, value=45, key="new_r_tiempo")
            r_desc = st.text_area("Descripción / Preparación", placeholder="Notas del chef...", key="new_r_desc")

            st.markdown("---")

            # --- BLOQUE 1: INGREDIENTES COMESTIBLES ---
            st.markdown("#### 🥣 1. Ingredientes de la Preparación")
            if insumos_comestibles:
                col_i1, col_i2, col_i3 = st.columns([4, 2, 2])
                ins_sel_nombre = col_i1.selectbox(
                    "Seleccionar Ingrediente Comestible",
                    options=list(insumos_comestibles.keys()),
                    key="sb_ingredientes"
                )
                ins_obj = insumos_comestibles[ins_sel_nombre]

                cant_ingrediente = col_i2.number_input(
                    f"Cantidad ({ins_obj['unidad_medida']})",
                    min_value=0.01,
                    step=1.0,
                    format="%.2f",
                    key="cant_ing"
                )

                if col_i3.button("➕ Añadir Ingrediente", use_container_width=True, key="btn_add_ing"):
                    costo_u = float(ins_obj["costo_unidad"] or 0)
                    st.session_state.borrador_ingredientes.append({
                        "insumo_id": ins_obj["id"],
                        "nombre": ins_obj["nombre"],
                        "rubro": ins_obj.get("rubro", "Sin Rubro"),
                        "cantidad": cant_ingrediente,
                        "unidad": ins_obj["unidad_medida"],
                        "costo_u": costo_u,
                        "subtotal": cant_ingrediente * costo_u
                    })
                    st.rerun()
            else:
                st.info("No tienes insumos comestibles registrados aún.")

            if st.session_state.borrador_ingredientes:
                st.caption("Ingredientes añadidos:")
                h1, h2, h3, h4, h5, h6, h7 = st.columns([3, 2, 2, 1.5, 1.5, 0.8, 0.8])
                h1.markdown("**Ingrediente**")
                h2.markdown("**Rubro**")
                h3.markdown("**Cantidad**")
                h4.markdown("**Costo U.**")
                h5.markdown("**Subtotal**")
                h6.markdown("**Editar**")
                h7.markdown("**Quitar**")

                indice_a_eliminar_ing = None
                for idx, item in enumerate(st.session_state.borrador_ingredientes):
                    f1, f2, f3, f4, f5, f6, f7 = st.columns([3, 2, 2, 1.5, 1.5, 0.8, 0.8])
                    f1.write(item["nombre"])
                    f2.write(item["rubro"])
                    f3.write(f"{item['cantidad']} {item['unidad']}")
                    f4.write(f"${item['costo_u']:,.2f}")
                    f5.write(f"${item['subtotal']:,.2f}")

                    if f6.button("✏️", key=f"edit_ing_{idx}", help="Editar ingrediente"):
                        st.session_state.edit_borrador_ing_idx = idx
                        st.rerun()

                    if f7.button("🗑️", key=f"del_ing_{idx}", help="Eliminar ingrediente"):
                        indice_a_eliminar_ing = idx

                    if st.session_state.edit_borrador_ing_idx == idx and insumos_comestibles:
                        with st.container(border=True):
                            st.markdown(f"**Editando fila #{idx + 1}:** {item['nombre']}")
                            opciones_ing = list(insumos_comestibles.keys())
                            idx_default_ing = opciones_ing.index(item["nombre"]) if item["nombre"] in opciones_ing else 0

                            ec1, ec2, ec3, ec4 = st.columns([3, 2, 1.5, 1.5])
                            nuevo_nombre_ing = ec1.selectbox(
                                "Ingrediente",
                                options=opciones_ing,
                                index=idx_default_ing,
                                key=f"edit_ing_sel_{idx}"
                            )
                            nuevo_ins_obj = insumos_comestibles[nuevo_nombre_ing]
                            nueva_cant_ing = ec2.number_input(
                                f"Cantidad ({nuevo_ins_obj['unidad_medida']})",
                                min_value=0.01,
                                step=1.0,
                                format="%.2f",
                                value=float(item["cantidad"]),
                                key=f"edit_ing_cant_{idx}"
                            )

                            if ec3.button("💾 Aplicar", key=f"apply_edit_ing_{idx}", use_container_width=True):
                                nuevo_costo_u = float(nuevo_ins_obj["costo_unidad"] or 0)
                                st.session_state.borrador_ingredientes[idx] = {
                                    "insumo_id": nuevo_ins_obj["id"],
                                    "nombre": nuevo_ins_obj["nombre"],
                                    "rubro": nuevo_ins_obj.get("rubro", "Sin Rubro"),
                                    "cantidad": nueva_cant_ing,
                                    "unidad": nuevo_ins_obj["unidad_medida"],
                                    "costo_u": nuevo_costo_u,
                                    "subtotal": nueva_cant_ing * nuevo_costo_u
                                }
                                st.session_state.edit_borrador_ing_idx = None
                                st.rerun()

                            if ec4.button("✖️ Cancelar", key=f"cancel_edit_ing_{idx}", use_container_width=True):
                                st.session_state.edit_borrador_ing_idx = None
                                st.rerun()

                if indice_a_eliminar_ing is not None:
                    st.session_state.borrador_ingredientes.pop(indice_a_eliminar_ing)
                    st.session_state.edit_borrador_ing_idx = None
                    st.rerun()

            st.markdown("---")

            # --- BLOQUE 2: PACKAGING Y EMPAQUE ---
            st.markdown("#### 📦 2. Packaging y Presentación")
            if insumos_packaging:
                col_p1, col_p2, col_p3 = st.columns([4, 2, 2])
                pkg_sel_nombre = col_p1.selectbox(
                    "Seleccionar Elemento de Packaging",
                    options=list(insumos_packaging.keys()),
                    key="sb_packaging"
                )
                pkg_obj = insumos_packaging[pkg_sel_nombre]

                cant_pkg = col_p2.number_input(
                    f"Cantidad ({pkg_obj['unidad_medida']})",
                    min_value=0.01,
                    step=1.0,
                    format="%.2f",
                    key="cant_pkg"
                )

                if col_p3.button("➕ Añadir Packaging", use_container_width=True, key="btn_add_pkg"):
                    costo_u = float(pkg_obj["costo_unidad"] or 0)
                    st.session_state.borrador_packaging.append({
                        "insumo_id": pkg_obj["id"],
                        "nombre": pkg_obj["nombre"],
                        "rubro": NOMBRE_RUBRO_PACKAGING,
                        "cantidad": cant_pkg,
                        "unidad": pkg_obj["unidad_medida"],
                        "costo_u": costo_u,
                        "subtotal": cant_pkg * costo_u
                    })
                    st.rerun()
            else:
                st.info("No tienes insumos asignados al rubro 'Empaque y Descartables'.")

            if st.session_state.borrador_packaging:
                st.caption("Packaging añadido:")
                hp1, hp2, hp3, hp4, hp5, hp6 = st.columns([3, 2, 1.5, 1.5, 0.8, 0.8])
                hp1.markdown("**Insumo Packaging**")
                hp2.markdown("**Cantidad**")
                hp3.markdown("**Costo U.**")
                hp4.markdown("**Subtotal**")
                hp5.markdown("**Editar**")
                hp6.markdown("**Quitar**")

                indice_a_eliminar_pkg = None
                for idx, item in enumerate(st.session_state.borrador_packaging):
                    fp1, fp2, fp3, fp4, fp5, fp6 = st.columns([3, 2, 1.5, 1.5, 0.8, 0.8])
                    fp1.write(item["nombre"])
                    fp2.write(f"{item['cantidad']} {item['unidad']}")
                    fp3.write(f"${item['costo_u']:,.2f}")
                    fp4.write(f"${item['subtotal']:,.2f}")

                    if fp5.button("✏️", key=f"edit_pkg_{idx}", help="Editar packaging"):
                        st.session_state.edit_borrador_pkg_idx = idx
                        st.rerun()

                    if fp6.button("🗑️", key=f"del_pkg_{idx}", help="Eliminar packaging"):
                        indice_a_eliminar_pkg = idx

                    if st.session_state.edit_borrador_pkg_idx == idx and insumos_packaging:
                        with st.container(border=True):
                            st.markdown(f"**Editando packaging #{idx + 1}:** {item['nombre']}")
                            opciones_pkg = list(insumos_packaging.keys())
                            idx_default_pkg = opciones_pkg.index(item["nombre"]) if item["nombre"] in opciones_pkg else 0

                            epc1, epc2, epc3, epc4 = st.columns([3, 2, 1.5, 1.5])
                            nuevo_nombre_pkg = epc1.selectbox(
                                "Packaging",
                                options=opciones_pkg,
                                index=idx_default_pkg,
                                key=f"edit_pkg_sel_{idx}"
                            )
                            nuevo_pkg_obj = insumos_packaging[nuevo_nombre_pkg]
                            nueva_cant_pkg = epc2.number_input(
                                f"Cantidad ({nuevo_pkg_obj['unidad_medida']})",
                                min_value=0.01,
                                step=1.0,
                                format="%.2f",
                                value=float(item["cantidad"]),
                                key=f"edit_pkg_cant_{idx}"
                            )

                            if epc3.button("💾 Aplicar", key=f"apply_edit_pkg_{idx}", use_container_width=True):
                                nuevo_costo_u = float(nuevo_pkg_obj["costo_unidad"] or 0)
                                st.session_state.borrador_packaging[idx] = {
                                    "insumo_id": nuevo_pkg_obj["id"],
                                    "nombre": nuevo_pkg_obj["nombre"],
                                    "rubro": NOMBRE_RUBRO_PACKAGING,
                                    "cantidad": nueva_cant_pkg,
                                    "unidad": nuevo_pkg_obj["unidad_medida"],
                                    "costo_u": nuevo_costo_u,
                                    "subtotal": nueva_cant_pkg * nuevo_costo_u
                                }
                                st.session_state.edit_borrador_pkg_idx = None
                                st.rerun()

                            if epc4.button("✖️ Cancelar", key=f"cancel_edit_pkg_{idx}", use_container_width=True):
                                st.session_state.edit_borrador_pkg_idx = None
                                st.rerun()

                if indice_a_eliminar_pkg is not None:
                    st.session_state.borrador_packaging.pop(indice_a_eliminar_pkg)
                    st.session_state.edit_borrador_pkg_idx = None
                    st.rerun()

            todos_los_items = st.session_state.borrador_ingredientes + st.session_state.borrador_packaging

            if todos_los_items:
                subtotal_ingredientes = sum(item["subtotal"] for item in st.session_state.borrador_ingredientes)
                subtotal_packaging = sum(item["subtotal"] for item in st.session_state.borrador_packaging)
                costo_operativo_new = float(r_tiempo) * costo_por_minuto
                total_receta = subtotal_ingredientes + subtotal_packaging + costo_operativo_new

                precio_sugerido_calculado = calcular_precio_sugerido(total_receta)

                st.markdown("---")
                st.markdown("#### 💰 Desglose de Costos y Precio de Venta")

                col_met1, col_met2, col_met3, col_met4, col_met5 = st.columns(5)
                col_met1.metric("Ingredientes", f"${subtotal_ingredientes:,.2f}")
                col_met2.metric("Packaging", f"${subtotal_packaging:,.2f}")
                col_met3.metric("Operativo (CIF)", f"${costo_operativo_new:,.2f}")
                col_met4.metric("Costo Total Lote", f"${total_receta:,.2f}")
                col_met5.metric("Precio Sugerido", f"${precio_sugerido_calculado:,.2f}")

                precio_venta_final = st.number_input(
                    "Precio Venta Inicial Final ($)",
                    min_value=0.0,
                    value=precio_sugerido_calculado,
                    step=100.0,
                    format="%.2f",
                    key="new_precio_venta_final"
                )

                cb1, cb2 = st.columns(2)
                if cb1.button("❌ Vaciar Borrador", use_container_width=True, key="btn_clear_new"):
                    st.session_state.borrador_ingredientes = []
                    st.session_state.borrador_packaging = []
                    st.session_state.edit_borrador_ing_idx = None
                    st.session_state.edit_borrador_pkg_idx = None
                    st.rerun()

                if cb2.button("💾 Guardar Receta y Alta en Catálogo", type="primary", use_container_width=True, key="btn_save_new"):
                    if not r_nombre.strip():
                        st.error("Ingresa el nombre de la receta.")
                    else:
                        try:
                            rec_res = supabase.table("recetas").insert({
                                "nombre": r_nombre.strip(),
                                "descripcion": r_desc.strip(),
                                "rendimiento_porciones": r_rendimiento,
                                "tiempo_preparacion_min": r_tiempo
                            }).execute()

                            receta_id = rec_res.data[0]["id"]

                            for item in todos_los_items:
                                supabase.table("receta_detalles").insert({
                                    "receta_id": receta_id,
                                    "insumo_id": item["insumo_id"],
                                    "cantidad": item["cantidad"]
                                }).execute()

                            supabase.table("productos").insert({
                                "nombre": r_nombre.strip(),
                                "receta_id": receta_id,
                                "categoria": "Tortas",
                                "precio_venta": precio_venta_final,
                                "stock_actual": 0.0,
                                "activo": True
                            }).execute()

                            st.success(f"🎉 ¡Receta y Producto **'{r_nombre}'** guardados con éxito!")
                            st.session_state.borrador_ingredientes = []
                            st.session_state.borrador_packaging = []
                            st.session_state.edit_borrador_ing_idx = None
                            st.session_state.edit_borrador_pkg_idx = None
                            st.rerun()
                        except Exception as e:
                            st.error(f"Error al guardar: {e}")

    # ---------------------------------------------------------
    # 3. EDITAR RECETA
    # ---------------------------------------------------------
    with tab_editar:
        st.subheader("✏️ Modificar Receta Existente")

        if "edit_item_idx" not in st.session_state:
            st.session_state.edit_item_idx = None

        res_recetas_edit = (
            supabase.table("recetas")
            .select("*, receta_detalles(*, insumos(*))")
            .order("nombre")
            .execute()
        )
        recetas_list = res_recetas_edit.data or []

        if recetas_list:
            dict_recetas_edit = {r["nombre"]: r for r in recetas_list}
            receta_sel_name = st.selectbox(
                "Selecciona una receta para modificar:",
                list(dict_recetas_edit.keys()),
                key="sb_editar_receta_sel"
            )
            receta_obj = dict_recetas_edit[receta_sel_name]

            if "edit_current_id" not in st.session_state or st.session_state.edit_current_id != receta_obj["id"]:
                st.session_state.edit_current_id = receta_obj["id"]
                st.session_state.edit_item_idx = None
                st.session_state.edit_nombre = receta_obj["nombre"]
                st.session_state.edit_descripcion = receta_obj.get("descripcion", "") or ""
                st.session_state.edit_rendimiento = int(receta_obj.get("rendimiento_porciones") or 1)
                st.session_state.edit_tiempo = int(receta_obj.get("tiempo_preparacion_min") or 0)

                detalles_cargados = []
                for d in receta_obj.get("receta_detalles", []):
                    ins = d.get("insumos")
                    if ins:
                        cant = float(d["cantidad"])
                        costo_u = float(ins["costo_unidad"] or 0)
                        rubro_ins = ins.get("rubro", "Sin Rubro")
                        detalles_cargados.append({
                            "insumo_id": ins["id"],
                            "nombre": ins["nombre"],
                            "rubro": rubro_ins,
                            "cantidad": cant,
                            "unidad": ins["unidad_medida"],
                            "costo_u": costo_u,
                            "subtotal": cant * costo_u
                        })
                st.session_state.edit_detalles = detalles_cargados

            c_e1, c_e2, c_e3 = st.columns([3, 1, 1])
            edit_nombre = c_e1.text_input("Nombre de la Receta *", value=st.session_state.edit_nombre, key="input_edit_nombre")
            edit_rendimiento = c_e2.number_input("Porciones / Rendimiento", min_value=1, value=st.session_state.edit_rendimiento, key="input_edit_rendimiento")
            edit_tiempo = c_e3.number_input("Tiempo (Mins)", min_value=0, value=st.session_state.edit_tiempo, key="input_edit_tiempo")
            edit_desc = st.text_area("Descripción / Preparación", value=st.session_state.edit_descripcion, key="input_edit_desc")

            st.markdown("---")

            res_ins_all = supabase.table("insumos").select("*").order("nombre").execute()
            todos_los_insumos = res_ins_all.data or []
            todos_los_insumos_dict = {i["nombre"]: i for i in todos_los_insumos}

            st.markdown("#### 🥣 Composición de Ingredientes y Packaging")

            if todos_los_insumos:
                col_add1, col_add2, col_add3 = st.columns([4, 2, 2])
                ins_sel_edit = col_add1.selectbox(
                    "Añadir Insumo o Packaging",
                    options=list(todos_los_insumos_dict.keys()),
                    key="sb_edit_add_insumo"
                )
                ins_obj_edit = todos_los_insumos_dict[ins_sel_edit]

                cant_edit_item = col_add2.number_input(
                    f"Cantidad ({ins_obj_edit['unidad_medida']})",
                    min_value=0.01,
                    step=1.0,
                    format="%.2f",
                    key="cant_edit_item"
                )

                if col_add3.button("➕ Añadir a Receta", use_container_width=True, key="btn_add_edit_item"):
                    costo_u = float(ins_obj_edit["costo_unidad"] or 0)
                    rubro_ins = ins_obj_edit.get("rubro", "Sin Rubro")
                    st.session_state.edit_detalles.append({
                        "insumo_id": ins_obj_edit["id"],
                        "nombre": ins_obj_edit["nombre"],
                        "rubro": rubro_ins,
                        "cantidad": cant_edit_item,
                        "unidad": ins_obj_edit["unidad_medida"],
                        "costo_u": costo_u,
                        "subtotal": cant_edit_item * costo_u
                    })
                    st.rerun()

            if st.session_state.edit_detalles:
                st.caption("Detalle actual de la receta:")
                eh1, eh2, eh3, eh4, eh5, eh6, eh7 = st.columns([3, 2, 2, 1.5, 1.5, 0.8, 0.8])
                eh1.markdown("**Insumo / Ítem**")
                eh2.markdown("**Rubro**")
                eh3.markdown("**Cantidad**")
                eh4.markdown("**Costo U.**")
                eh5.markdown("**Subtotal**")
                eh6.markdown("**Editar**")
                eh7.markdown("**Quitar**")

                idx_to_remove = None
                opciones_ins_edit = list(todos_los_insumos_dict.keys())

                for idx, item in enumerate(st.session_state.edit_detalles):
                    ef1, ef2, ef3, ef4, ef5, ef6, ef7 = st.columns([3, 2, 2, 1.5, 1.5, 0.8, 0.8])
                    ef1.write(item["nombre"])
                    ef2.write(item["rubro"])
                    ef3.write(f"{item['cantidad']} {item['unidad']}")
                    ef4.write(f"${item['costo_u']:,.2f}")
                    ef5.write(f"${item['subtotal']:,.2f}")

                    if ef6.button("✏️", key=f"btn_edit_row_{idx}", help="Editar ítem"):
                        st.session_state.edit_item_idx = idx
                        st.rerun()

                    if ef7.button("🗑️", key=f"del_edit_item_{idx}", help="Quitar ítem"):
                        idx_to_remove = idx

                    if st.session_state.edit_item_idx == idx and opciones_ins_edit:
                        with st.container(border=True):
                            st.markdown(f"**Editando ítem #{idx + 1}:** {item['nombre']}")
                            idx_default = opciones_ins_edit.index(item["nombre"]) if item["nombre"] in opciones_ins_edit else 0

                            iec1, iec2, iec3, iec4 = st.columns([3, 2, 1.5, 1.5])
                            nuevo_nombre_ins = iec1.selectbox(
                                "Insumo o Packaging",
                                options=opciones_ins_edit,
                                index=idx_default,
                                key=f"edit_row_sel_{idx}"
                            )
                            nuevo_ins_obj = todos_los_insumos_dict[nuevo_nombre_ins]
                            nueva_cant_ins = iec2.number_input(
                                f"Cantidad ({nuevo_ins_obj['unidad_medida']})",
                                min_value=0.01,
                                step=1.0,
                                format="%.2f",
                                value=float(item["cantidad"]),
                                key=f"edit_row_cant_{idx}"
                            )

                            if iec3.button("💾 Aplicar", key=f"apply_edit_row_{idx}", use_container_width=True):
                                nuevo_costo_u = float(nuevo_ins_obj["costo_unidad"] or 0)
                                rubro_nuevo = nuevo_ins_obj.get("rubro", "Sin Rubro")
                                st.session_state.edit_detalles[idx] = {
                                    "insumo_id": nuevo_ins_obj["id"],
                                    "nombre": nuevo_ins_obj["nombre"],
                                    "rubro": rubro_nuevo,
                                    "cantidad": nueva_cant_ins,
                                    "unidad": nuevo_ins_obj["unidad_medida"],
                                    "costo_u": nuevo_costo_u,
                                    "subtotal": nueva_cant_ins * nuevo_costo_u
                                }
                                st.session_state.edit_item_idx = None
                                st.rerun()

                            if iec4.button("✖️ Cancelar", key=f"cancel_edit_row_{idx}", use_container_width=True):
                                st.session_state.edit_item_idx = None
                                st.rerun()

                if idx_to_remove is not None:
                    st.session_state.edit_detalles.pop(idx_to_remove)
                    st.session_state.edit_item_idx = None
                    st.rerun()

            if st.session_state.edit_detalles:
                sub_ing = sum(item["subtotal"] for item in st.session_state.edit_detalles if item["rubro"] != NOMBRE_RUBRO_PACKAGING)
                sub_pkg = sum(item["subtotal"] for item in st.session_state.edit_detalles if item["rubro"] == NOMBRE_RUBRO_PACKAGING)
                costo_operativo_edit = float(edit_tiempo) * costo_por_minuto
                total_receta_edit = sub_ing + sub_pkg + costo_operativo_edit
                precio_sug_edit = calcular_precio_sugerido(total_receta_edit)

                st.markdown("---")
                st.markdown("#### 💰 Resumen de Costos Actualizados")
                em1, em2, em3, em4, em5 = st.columns(5)
                em1.metric("Ingredientes", f"${sub_ing:,.2f}")
                em2.metric("Packaging", f"${sub_pkg:,.2f}")
                em3.metric("Operativo (CIF)", f"${costo_operativo_edit:,.2f}")
                em4.metric("Costo Total Lote", f"${total_receta_edit:,.2f}")
                em5.metric("Precio Sugerido", f"${precio_sug_edit:,.2f}")

                if st.button("💾 Guardar Cambios de la Receta", type="primary", use_container_width=True, key="btn_save_edit_receta"):
                    if not edit_nombre.strip():
                        st.error("El nombre de la receta es obligatorio.")
                    else:
                        try:
                            supabase.table("recetas").update({
                                "nombre": edit_nombre.strip(),
                                "descripcion": edit_desc.strip(),
                                "rendimiento_porciones": edit_rendimiento,
                                "tiempo_preparacion_min": edit_tiempo
                            }).eq("id", receta_obj["id"]).execute()

                            supabase.table("receta_detalles").delete().eq("receta_id", receta_obj["id"]).execute()

                            for item in st.session_state.edit_detalles:
                                supabase.table("receta_detalles").insert({
                                    "receta_id": receta_obj["id"],
                                    "insumo_id": item["insumo_id"],
                                    "cantidad": item["cantidad"]
                                }).execute()

                            res_prod_check = supabase.table("productos").select("*").eq("receta_id", receta_obj["id"]).execute()
                            prods_asoc = res_prod_check.data or []
                            if prods_asoc:
                                supabase.table("productos").update({
                                    "nombre": edit_nombre.strip()
                                }).eq("id", prods_asoc[0]["id"]).execute()

                            st.success(f"🎉 ¡Receta **'{edit_nombre.strip()}'** actualizada con éxito!")
                            del st.session_state.edit_current_id
                            del st.session_state.edit_detalles
                            st.session_state.edit_item_idx = None
                            st.rerun()
                        except Exception as e:
                            st.error(f"Error al actualizar la receta: {e}")
            else:
                st.warning("La receta debe tener al menos un ingrediente o elemento de packaging.")
        else:
            st.info("No hay recetas registradas para editar.")

    # ---------------------------------------------------------
    # 4. REGISTRAR PRODUCCIÓN
    # ---------------------------------------------------------
    with tab_producir:
        st.subheader("👨‍🍳 Cocinar / Producir Lotes")
        st.caption("Al confirmar, se descontarán tanto las materias primas como el packaging utilizado.")

        try:
            res_rec = (
                supabase.table("recetas")
                .select("*, receta_detalles(*, insumos(*))")
                .order("nombre")
                .execute()
            )
            recetas_prod = res_rec.data or []

            if recetas_prod:
                dict_r_prod = {r["nombre"]: r for r in recetas_prod}
                r_seleccionada = st.selectbox("Seleccionar Receta a Cocinar", list(dict_r_prod.keys()), key="sb_prod_receta")
                receta_obj = dict_r_prod[r_seleccionada]

                cp1, cp2, cp3 = st.columns(3)
                lotes = cp1.number_input("Cantidad de Tandas / Lotes a Cocinar", min_value=1, value=1, key="num_prod_lotes")
                rendimiento_base = receta_obj["rendimiento_porciones"] or 1
                porciones_totales = lotes * rendimiento_base
                minutos_base = float(receta_obj.get("tiempo_preparacion_min") or 0)
                minutos_totales = minutos_base * lotes

                cp2.metric("Unidades/Porciones Producidas", porciones_totales)
                cp3.metric("Tiempo Total Estimado", f"{minutos_totales:,.0f} min")

                st.markdown("##### 🔍 Verificación de Stock (Ingredientes + Packaging)")
                detalles = receta_obj.get("receta_detalles", [])

                suficiente = True
                items_produccion = []
                costo_insumos_prod = 0.0
                costo_packaging_prod = 0.0

                for d in detalles:
                    ins = d.get("insumos")
                    if ins:
                        cant_requerida = float(d["cantidad"]) * lotes
                        stock_actual = float(ins["stock_actual"] or 0)
                        costo_u = float(ins["costo_unidad"] or 0)
                        subtotal_prod = cant_requerida * costo_u

                        ok = stock_actual >= cant_requerida
                        if not ok:
                            suficiente = False

                        rubro_ins = ins.get("rubro", "")
                        is_pkg = rubro_ins == NOMBRE_RUBRO_PACKAGING
                        if is_pkg:
                            costo_packaging_prod += subtotal_prod
                        else:
                            costo_insumos_prod += subtotal_prod

                        tipo_label = "📦 Packaging" if is_pkg else "🥣 Ingrediente"

                        items_produccion.append({
                            "insumo_id": ins["id"],
                            "tipo": tipo_label,
                            "nombre": ins["nombre"],
                            "requerido": cant_requerida,
                            "stock_actual": stock_actual,
                            "unidad": ins["unidad_medida"],
                            "estado": "✅ OK" if ok else "❌ Falta Stock"
                        })

                st.dataframe(
                    pd.DataFrame(items_produccion)[["tipo", "nombre", "requerido", "stock_actual", "unidad", "estado"]],
                    use_container_width=True,
                    hide_index=True
                )

                # Prorrateo del costo operativo por tanda y por lote
                costo_operativo_total = minutos_totales * costo_por_minuto
                costo_operativo_por_lote = costo_operativo_total / lotes if lotes > 0 else 0.0
                costo_total_produccion = costo_insumos_prod + costo_packaging_prod + costo_operativo_total
                costo_por_porcion = costo_total_produccion / porciones_totales if porciones_totales > 0 else 0.0

                st.markdown("##### 📊 Prorrateo de Costos de Esta Producción")
                pr1, pr2, pr3, pr4 = st.columns(4)
                pr1.metric("CIF Total Producción", f"${costo_operativo_total:,.2f}")
                pr2.metric("CIF por Lote", f"${costo_operativo_por_lote:,.2f}")
                pr3.metric("Costo Total Producción", f"${costo_total_produccion:,.2f}")
                pr4.metric("Costo por Porción/Unidad", f"${costo_por_porcion:,.2f}")

                if not suficiente:
                    st.error("⚠️ No hay suficiente stock de insumos o packaging para producir estas tandas.")

                if st.button("🍳 Confirmar Producción", type="primary", disabled=not suficiente, use_container_width=True, key="btn_conf_prod"):
                    for item in items_produccion:
                        nuevo_stock_insumo = item["stock_actual"] - item["requerido"]
                        supabase.table("insumos").update({"stock_actual": nuevo_stock_insumo}).eq("id", item["insumo_id"]).execute()

                    res_p = supabase.table("productos").select("*").eq("receta_id", receta_obj["id"]).execute()
                    prods_asociados = res_p.data or []

                    if prods_asociados:
                        prod_target = prods_asociados[0]
                        stock_prod_actual = float(prod_target.get("stock_actual") or 0.0)
                        nuevo_stock_prod = stock_prod_actual + porciones_totales

                        supabase.table("productos").update({"stock_actual": nuevo_stock_prod}).eq("id", prod_target["id"]).execute()
                        st.success(f"🎉 ¡Producción registrada! Se descontaron insumos/packaging y se sumaron **+{porciones_totales} unidades** al catálogo.")
                    else:
                        costo_lote = (
                            sum(
                                float(d["cantidad"]) * float(d.get("insumos", {}).get("costo_unidad") or 0)
                                for d in detalles
                            )
                            + (minutos_base * costo_por_minuto)
                        )
                        precio_sug_fallback = calcular_precio_sugerido(costo_lote)

                        supabase.table("productos").insert({
                            "nombre": receta_obj["nombre"],
                            "receta_id": receta_obj["id"],
                            "categoria": "Tortas",
                            "precio_venta": precio_sug_fallback,
                            "stock_actual": porciones_totales,
                            "activo": True
                        }).execute()
                        st.success(f"🎉 ¡Producción registrada y producto **'{receta_obj['nombre']}'** creado en catálogo!")

                    st.rerun()
            else:
                st.info("No hay recetas disponibles.")
        except Exception as e:
            st.error(f"Error en la pantalla de producción: {e}")
