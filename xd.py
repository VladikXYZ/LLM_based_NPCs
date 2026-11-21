import llama_cpp

# Returns a bytes object containing the system compile flags, which we decode to a string
print(llama_cpp.llama_print_system_info().decode('utf-8'))