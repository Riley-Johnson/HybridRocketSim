import rocketcea.cea_obj
from rocketcea.cea_obj_w_units import CEA_Obj
from CoolProp.CoolProp import PropsSI
import os
import math
import json
import csv
from timeit import default_timer as timer
from proptools import nozzle
import matplotlib.pyplot as plt
import numpy as np


def load_json(file_path):

    try:
        with open(file_path, 'r') as file:
            return json.load(file)
    except FileNotFoundError:
        print(f"Error: File not found at path: {file_path}")
        return None
    except json.JSONDecodeError as e:
        print(f"Error: Failed to decode JSON. {e}")
        return None
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
        return None


def main():
    print("Program starting")

    start_time = timer()

    file_path = os.path.join('..', 'data', 'input.json')  # Moving up one directory and into data
    data = load_json(file_path)

    # import sim values
    try:

        l_g = data['fuel grain']['grain length (meters)']
        dia_g = data['fuel grain']['grain diameter (meters)']
        dia_p = data['fuel grain']['port diameter (meters)']
        fuel = data['fuel grain']['fuel type']

        t_t = data['n2o tank']['n2o temperature (kelvin)']
        v_t = data['n2o tank']['n2o tank volume (meters^3)']
        m_t = data['n2o tank']['n2o mass (kg)']

        dia_t = data['nozzle']['throat diameter (meters)']
        a_t_n = (dia_t / 2) ** 2 * math.pi
        dia_e = data['nozzle']['exit diameter (meters)']
        a_e_n = (dia_e / 2) ** 2 * math.pi
        c_star_eff = data['nozzle']['c-star efficiency']

        hz = data['sim frequency (hz)']

        dia_i = data['injector']['injector diameter (meters)']
        a_i = math.pi * (dia_i / 2) ** 2
        num_i = data['injector']['number of injectors']
        m_dot_i = data['injector']['initial mass flow (kg/s)']
        c_d_i = data['injector']['main discharge coefficient']
        c_d_i_spc = data['injector']['spc discharge coefficient']
        l_i = data['injector']['injector length (meters)']

        p_a = data['nozzle']['ambient pressure (pascals)']
        dry_v_c = data['nozzle']['total chamber volume (meters^3)']

        injector_model = data['injector']['injector model']

    except KeyError as e:
        print(f"Error: Missing expected key in input data: {e}")
        return

    possible_injector_models = ["SPI", "HEM", "SPC", "FML", "DYER"]

    if injector_model not in possible_injector_models:
        print("Error: Selected injector model is not in list")
        exit()

    print("Input data successfully imported")

    # open the fuels json file
    file_path = os.path.join('..', 'data', 'fuels.json')  # Moving up one directory and into fuels
    data = load_json(file_path)

    # import fuel data
    try:

        a = data[fuel]['a']
        n = data[fuel]['n']
        rho_f = data[fuel]['density']
        n_c = len(data[fuel]["CEAString"])

        card_string = ""

        for i in range(n_c):

            compound = " ".join(("compound", str(i+1)))
            composition = data[fuel]["CEAString"][compound]["composition"]
            m_percent = data[fuel]["CEAString"][compound]["mass percent"]
            hf = data[fuel]["CEAString"][compound]["h_formation"]
            temp = data[fuel]["CEAString"][compound]["temp"]

            card_string = "   ".join((card_string, "fuel ", fuel, composition, m_percent, hf, temp))
            rocketcea.cea_obj.add_new_fuel(fuel, card_string)

            print("Fuel selected:", card_string)

    except KeyError as e:
        print(f"Error: Missing expected key in fuel data: {e}")
        return

    print("Fuel data successfully imported")

    # init lists
    d_temp_list = []
    time_list = [0]

    # calc timestep
    d_time = 1 / hz

    # calc expansion ratio
    eps = a_e_n / a_t_n

    # init values
    time = 0
    time_rounded = 0
    m_g = 0
    impulse = 0
    p_c = p_a
    r_gas = 8.314472
    r_n2o = 188.91
    m_t_initial = m_t
    m_f_initial = l_g * math.pi * rho_f * ((dia_g / 2) ** 2 - (dia_p / 2) ** 2)
    vapor_phase = 0
    graph_period = 5

    # calc tank pressure
    p_t = PropsSI('P', 'T', t_t, 'Q', 1, 'NitrousOxide')

    # calc density of ox liquid and gas
    rho_l = PropsSI('D', 'T|liquid', t_t, 'P', p_t, 'NitrousOxide')
    rho_v = PropsSI('D', 'T|gas', t_t, 'P', p_t, 'NitrousOxide')

    # calc mass of ox liquid and gas
    m_l = (v_t - m_t / rho_v) / (1 / rho_l - 1 / rho_v)
    m_v = m_t - m_l

    # create object for propellant mixture and define metric units
    C = CEA_Obj(oxName='N2O', fuelName=fuel, pressure_units="Pa",
                isp_units="m/sec", cstar_units="m/sec",
                temperature_units="K", density_units="kg/m^3", enthalpy_units="J/kg")

    # field names
    fields = ["time (s)", "mass tank (kg)", "mass tank vapor (kg)", "mass tank liquid (kg)",
              "injector mass flow (kg/s)", "fuel mass flow (kg/s)", "total mass flow (kg/s)", "OF", "temperature tank (K)",
              "pressure tank (Pa)", "pressure chamber (Pa)", "c-star (m/s)", "nozzle mass flow (kg/s)",
              "thrust (N)", 'nozzle choke', 'expansion']

    # name of csv file
    file_path = os.path.join('..', 'data', 'output.csv')

    # writing to csv file
    with open(file_path, 'w') as csvfile:
        csvwriter = csv.writer(csvfile)

        # writing the fields
        csvwriter.writerow(fields)

    graph_loop = 0

    data = [m_t, m_v, m_l, p_t, 0, 0, 1]

    # Create 6 subplots
    fig, axes = plt.subplots(2, 2, figsize=(12, 9))
    plt.subplots_adjust(hspace=0.35, wspace=0.3, left=0.1, right=0.95, top=0.95, bottom=0.08)
    axes = axes.flatten()

    # Line color pool
    colors = ["tab:red", "tab:orange", "tab:olive", "g", "b", "tab:purple", "deeppink", "lime"]

    line_labels = [
        ["Total", "Vapor", "Liquid"],  # Subplot 0: 3 lines
        ["Tank", "Chamber"],  # Subplot 1: 2 lines
        ["Thrust"],  # Subplot 2: 1 line
        ["Mixture Ratio"],  # Subplot 3: 1 line
    ]

    lines = []
    color_index = 0
    for ax, labels in zip(axes, line_labels):
        subplot_lines = []
        for label in labels:
            line, = ax.plot([], [], color=colors[color_index % len(colors)], label=label)
            subplot_lines.append(line)
            color_index += 1
        lines.append(subplot_lines)

    # Update function
    def update_plots(data, vapor_phase_time=None):
        data_index = 0  # to iterate over your `data` list
        for i, ax_lines in enumerate(lines):
            if len(ax_lines) > 1:
                axes[i].legend(loc='upper right')
            ax = axes[i]
            ax.relim()
            ax.autoscale_view()
            ax.set_ylim(bottom=0, top=1.05 * max(data[data_index]))
            if vapor_phase_time is not None:
                if hasattr(ax, 'event_line'):
                    ax.event_line.remove()
                ax.event_line = ax.axvline(x=vapor_phase_time - graph_period * d_time / 2, color='red', linestyle='--', alpha=0.7)
                ax.text(time_vapor_phase - graph_period * d_time, 0.98 * max(data[data_index]),'Vapor Phase', ha='center', va='center' ,rotation='horizontal', color="red", backgroundcolor="white", size="x-small")
            for line in ax_lines:
                line.set_xdata(time_list)
                line.set_ydata(data[data_index])
                data_index += 1

        # Set titles
        titles = [
            "Tank Masses",
            "Pressures",
            "Thrust",
            "Mixture Ratio"
        ]

        y_labels = [
            "Mass (kg)",
            "Pressure (Pa)",
            "Thrust (N)",
            "Mixture Ratio"
        ]

        i = 0
        for ax, title in zip(axes, titles):
            ax.set_title(title)
            ax.set_xlabel("Time (s)")
            ax.set_ylabel(y_labels[i])
            i += 1

        plt.draw()

    while m_t > 0:

        if m_l > 0:

            m_t = m_t - m_dot_i * d_time

            # calc density of ox liquid and gas
            rho_l = PropsSI('D', 'T|liquid', t_t, 'P', p_t, 'NitrousOxide')
            rho_v = PropsSI('D', 'T|gas', t_t, 'P', p_t, 'NitrousOxide')

            # calc mass of ox liquid and gas
            m_l = (v_t - m_t / rho_v) / (1 / rho_l - 1 / rho_v)
            old_m_v = m_v
            m_v = m_t - m_l

            # calc heat of vaporization
            h_v = PropsSI('H', 'T', t_t, 'Q', 1, 'NitrousOxide')
            h_l = PropsSI('H', 'T', t_t, 'Q', 0, 'NitrousOxide')
            h_t = h_v - h_l

            # calc change in vapor mass
            d_m_v = m_v - old_m_v

            # calc change in heat in tank
            d_q = -1 * d_m_v * h_t

            # calc heat capacities of nitrous liquid and vapor
            c_v = PropsSI('C', 'T', t_t, 'Q', 1, 'NitrousOxide')
            c_l = PropsSI('C', 'T', t_t, 'Q', 0, 'NitrousOxide')

            # cal change in temperature of nitrous tank from vaporization
            d_temp = d_q / (c_l * m_l + c_v * m_v)

            # smooth d_temp values
            if len(d_temp_list) > 5:
                d_temp_list.pop(0)
                d_temp_list.append(d_temp)
            else:
                d_temp_list.append(d_temp)

            d_temp = sum(d_temp_list) / len(d_temp_list)

            # calculate new temperature and pressure from delta T
            t_t += d_temp
            p_t = PropsSI('P', 'T', t_t, 'Q', 0, 'NitrousOxide')

            if p_c > p_t:
                print("Error: simulation hit negative delta pressure over the injector")


        elif p_t > 1.01 * p_a:  # Tank blow down model

            if vapor_phase == 0:
                time_vapor_phase = time

            vapor_phase = 1
            injector_model = "SPC"
            c_d_i = c_d_i_spc

            z_old = p_t / (m_t / v_t) / r_n2o / t_t

            m_t_old = m_t

            m_t = m_t - m_dot_i * d_time
            m_v = m_t

            gamma = 1.31

            z_converge = 0

            while z_converge == 0:

                rho_t = m_t / v_t
                z_new = p_t / (rho_t) / r_n2o / t_t

                t_new_ratio = (z_new * m_t / z_old / m_t_old) ** (gamma - 1)
                t_t = t_t * t_new_ratio

                if z_new / z_old < 1.0000001:
                    z_converge = 1
                    p_t = PropsSI('P', 'T', t_t, 'D', rho_t, 'NitrousOxide')
                else:
                    z_old = z_new

        else:

            break

        if injector_model == 'FML' or injector_model == 'HEM' or injector_model == 'DYER':

            p_c_choked = -0.0000000166 * p_t ** 2 + 0.7918506494 * p_t + 52396.428571404

            # calculate specific entropies of L1, L2, and V2
            s_1 = PropsSI("S", "P", p_t, "Q", 0, "NitrousOxide")
            s_l_2 = PropsSI("S", "P", p_c, "Q", 0, "NitrousOxide")
            s_v_2 = PropsSI("S", "P", p_c, "Q", 1, "NitrousOxide")

            # calc vapor mass fraction
            x = (s_1 - s_l_2) / (s_v_2 - s_l_2)

            # calculate specific enthalpies
            h_1 = PropsSI("H", "P", p_t, "Q", 0, "NitrousOxide")
            h_l_2 = PropsSI("H", "P", p_c, "Q", 0, "NitrousOxide")
            h_v_2 = PropsSI("H", "P", p_c, "Q", 1, "NitrousOxide")
            h_2 = x * h_v_2 + (1 - x) * h_l_2

            # calc average density after injector
            rho_v_2 = PropsSI("D", "P", p_c, "Q", 1, "NitrousOxide")
            rho_l_2 = PropsSI("D", "P", p_c, "Q", 0, "NitrousOxide")
            rho_2 = 1 / (x / rho_v_2 + (1 - x) / rho_l_2)

            # calculate mass flow using HEM model
            m_dot_hem = a_i * rho_2 * ((2 * (h_1 - h_2)) ** 0.5)

            if p_c < p_c_choked:
                m_dot_hem_choked = -0.0000000007 * p_c_choked ** 2 + 0.0098090233 * p_c_choked + 2595.310138294
                m_dot_hem_c = a_i * m_dot_hem_choked

            else:
                m_dot_hem_c = m_dot_hem

        if injector_model == 'FML' or injector_model == 'SPC':

            p_i_crit = -0.0000000011 * p_t ** 2 + 0.6314935065 * p_t + 26055.9523809716

            dp_dtemp_constrho = PropsSI('d(P)/d(T)|D', 'P', p_t, 'Q', 1, 'NitrousOxide')
            dd_dtemp_constp = PropsSI('d(D)/d(T)|P', 'P', p_t, 'Q', 1, 'NitrousOxide')

            dv_dtemp_constp = -dd_dtemp_constp / (PropsSI('D', 'P', p_t, 'Q', 1, 'NitrousOxide')) ** 2

            m_mol = PropsSI('M', 'P', p_t, 'Q', 1, 'NitrousOxide')

            r_star = r_gas / m_mol

            v_spec = 1 / rho_v

            dz_dtemp_constp = p_t / r_star * (dv_dtemp_constp / t_t - v_spec / (t_t ** 2))
            dz_dtemp_constrho = 1 / (rho_v * r_star) * (dp_dtemp_constrho / t_t - p_t / (t_t ** 2))

            z = PropsSI('Z', 'P', p_t, 'Q', 1, 'NitrousOxide')

            c_constp = PropsSI('d(Hmass)/d(T)|P', 'P', p_t, 'Q', 1, 'NitrousOxide')
            c_constv = PropsSI('d(Hmass)/d(T)|D', 'P', p_t, 'Q', 1, 'NitrousOxide')

            gamma_i = c_constp / c_constv

            n_i = gamma_i * (z + t_t * dz_dtemp_constrho) / (z + t_t * dz_dtemp_constp)

            #critical_pressure_ratio = (2 / (gamma_i + 1)) ** (gamma_i / (gamma_i - 1))
            #p_i_crit = p_t * critical_pressure_ratio

            if p_c <= p_i_crit:
                m_dot_spc = a_i * (n_i * rho_v * p_t * (2 / (n_i + 1)) ** ((n_i + 1) / (n_i - 1))) ** 0.5
            else:
                m_dot_spc = a_i * (2 * rho_v * p_t * (n_i / (n_i - 1)) * (
                            (p_c / p_t) ** (2 / n_i) - (p_c / p_t) ** ((n_i + 1) / n_i))) ** 0.5

        if injector_model == 'DYER':

            p_v = PropsSI('P', 'T', t_t, 'Q', 1, 'NitrousOxide')
            k_dyer = math.sqrt((p_t - p_c) / (p_v - p_c))

            m_dot_dyer = a_i * (1 / (1 + k_dyer) * rho_2 * ((2 * (h_1 - h_2)) ** 0.5) + (k_dyer / (1 + k_dyer)) * (2 * rho_l * (p_t - p_c)) ** 0.5)

            m_dot_i = c_d_i * m_dot_dyer

        if injector_model == 'FML':

            slip_vel = (rho_l / rho_v) ** 0.3333
            alpha_factor = 1 / (1 + ((1 - x) / x) * slip_vel * rho_v / rho_l)

            m_dot_fml = c_d_i * ((1 - alpha_factor) * m_dot_spc + alpha_factor * m_dot_hem_c)

            m_dot_i = m_dot_fml

        if injector_model == 'HEM':
            m_dot_i = c_d_i * m_dot_hem

        if injector_model == 'SPC':
            m_dot_i = c_d_i * m_dot_spc

        if injector_model == 'SPI':
            m_dot_i = c_d_i * a_i * (2 * rho_l * (p_t - p_c)) ** 0.5

        # account for amount of injectors in total mass flow
        m_dot_i = m_dot_i * num_i

        # calculate fuel mass flow stuffs
        a_p = (dia_p / 2) ** 2 * math.pi

        # calc regression rate from a and n model
        r_dot = a * (m_dot_i / a_p / 10) ** n / 1000

        # calculate new port diameter from regression rate x timestep
        dia_p = 2 * (d_time * r_dot) + dia_p

        # calculate new port area from new port diameter
        old_a_p = a_p
        a_p = (dia_p / 2) ** 2 * math.pi

        # calc fuel mass flow rate from change in volume of fuel x density
        d_m_f = (a_p - old_a_p) * l_g * rho_f

        # calc stuffs for v_dot
        a_g = math.pi * ((dia_g / 2) ** 2 - a_p)
        v_g = a_g * l_g
        v_c = (dry_v_c - v_g)

        # calculate the oxidizer to fuel ratio
        of = m_dot_i * d_time / d_m_f

        gamma_n = C.get_exit_MolWt_gamma(Pc=p_c, MR=of, eps=eps, frozen=0)[1]

        # Predict engine performance
        c_f = nozzle.thrust_coef(p_c, p_a, gamma_n)  # Thrust coefficient [units: dimensionless]
        c_star_theor = C.get_Cstar(Pc=p_c, MR=of)
        c_star_real = c_star_theor * c_star_eff
        isp = c_f * c_star_real / nozzle.g  # Specific impulse [units: second]
        m_dot_n = a_t_n * p_c / c_star_real  # Propellant mass flow [units: kilogram second**-1]

        # find difference between gases generated and gases through nozzle
        d_m_gen = d_m_f + m_dot_i * d_time
        m_dot_gain = d_m_gen / d_time - m_dot_n

        # calc mass of gas in the combustion chamber
        m_g += m_dot_gain * d_time

        # find derivative of chamber pressure
        v_dot_c = d_m_f / rho_f / d_time
        p_dot_c = p_c * (m_dot_gain / m_g - v_dot_c / v_c)

        # calc new chamber pressure
        p_c += p_dot_c * d_time

        # Find ISP and exit pressure/expansion stuffs
        isp_tup = C.estimate_Ambient_Isp(Pc=p_c, MR=of, eps=eps, Pamb=p_a, frozen=0, frozenAtThroat=0)
        expansion = isp_tup[1]

        # Find thrust
        thrust = a_t_n * p_c * c_f

        # Update summative quantities
        time += d_time
        impulse += d_time * thrust

        # Print sim time for each second
        if math.floor(time) > time_rounded:
            print("Time:", round(time, 0), "s", "    Tank Mass:", round(m_t / m_t_initial * 100, 2), "%")
            time_rounded = round(time, 0)

        new_data = [time, m_t, m_v, m_l, m_dot_i, d_m_f / d_time, m_dot_n, of, t_t, p_t, p_c, c_star_real, m_dot_n, thrust]

        # Round data
        for i in range(len(new_data)):
            new_data[i] = round(new_data[i], 5)

        # Add expansion number and phrase
        new_data.append(expansion)

        # Append data to CSV file
        with open(file_path, 'a', newline='') as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(new_data)

        # Updating graph data
        if graph_loop % graph_period == 0:
            time_list.append(time)

            # New data point to add
            new_data = [m_t, m_v, m_l, p_t, p_c, thrust, of]

            for i in range(len(data)):
                data[i] = np.append(data[i], new_data[i])

            # Update the plots
            if vapor_phase == 0:
                update_plots(data)
            else:
                update_plots(data, time_vapor_phase)

            plt.pause(0.0005)

        graph_loop += 1

    end_time = timer()
    avrg_isp = impulse / (m_t_initial + (m_f_initial - (l_g * math.pi * rho_f * ((dia_g / 2) ** 2 - (dia_p / 2) ** 2)))) / 9.8

    print("--- SIMULATION ---")
    print("Simulation Time: ", round(end_time - start_time, 3), "s")
    print("Number of Time Steps:", round(time * hz))
    print()
    print("----- MOTOR -----")
    print("Burn Time:", round(time, 3), "s")
    print("Total Impulse: ", round(impulse, 3), "N-s")
    print("Average ISP: ", round(avrg_isp, 3), "s")

    plt.show()

main()