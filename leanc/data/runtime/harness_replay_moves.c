enum { ALIGNMENT = 32, MOVED = 3 * ALIGNMENT };

static __attribute__((used)) _Alignas(ALIGNMENT) char before_the_data[MOVED] = {1};
static __attribute__((used)) _Alignas(ALIGNMENT) char before_the_zeros[MOVED];
static __attribute__((used)) _Alignas(ALIGNMENT) const char before_the_constants[MOVED] = {1};
