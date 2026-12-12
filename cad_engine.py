"""Electrical schematic backend. Legacy fabricated ESP32 placeholder disabled.

There is NO verified automatic netlist-to-U/G/O implementation here yet.
A caller must not receive a fabricated circuit for a real assignment.
"""
class CADSpecNotSupported(ValueError):
    pass

def generate_schematic_vector(output_prefix: str, title: str = "Электрическая принципиальная схема",
                              author: str = "ИИ Инженер", description: str = "") -> dict:
    raise CADSpecNotSupported(
        "Построение электрической схемы по текстовому ТЗ отключено: исходный V13 "
        "выдавал неизменный пример ESP32/I2C независимо от задания. "
        "Требуется утверждённая схема соединений и библиотека проверенных УГО."
    )
