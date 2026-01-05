# smooth d_temp values
if len(d_temp_list) > 5:
    d_temp_list.pop(0)
    d_temp_list.append(d_temp)
else:
    d_temp_list.append(d_temp)

d_temp = sum(d_temp_list) / len(d_temp_list)