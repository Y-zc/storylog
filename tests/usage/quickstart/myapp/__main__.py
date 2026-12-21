from myapp.orders import place_order
from storylog import basic_config

basic_config()  # JSON lines on standard error; format="text" to read them yourself
place_order("o-1")
