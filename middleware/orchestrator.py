import crypto_native  # Imports the compiled bindings

# Python calls the binding, which runs the C++ Engine code
offset = crypto_native.setup_check()
print(offset)
