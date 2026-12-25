/* The vector intrinsics CBMC answers with library models, natively and in CBMC, against scalar arithmetic. */
#include <smmintrin.h>

#ifdef __CPROVER__
#define AGREE(condition, text) __CPROVER_assert((condition), text)
#else
#include <stdio.h>
static int disagreements;
#define AGREE(condition, text) ((condition) ? (void)0 : (void)(disagreements++, fprintf(stderr, "%s\n", text)))
#endif

enum { LANES = 8, PAIR = 4 };

static int clamped(int value, int low, int high)
{
    return value < low ? low : value > high ? high : value;
}

static void check_lanes(const short *a, const short *b)
{
    __m128i left = _mm_set_epi16(a[7], a[6], a[5], a[4], a[3], a[2], a[1], a[0]);
    __m128i right = _mm_set_epi16(b[7], b[6], b[5], b[4], b[3], b[2], b[1], b[0]);
    short low[LANES];
    unsigned short floor[LANES];
    _mm_storeu_si128((__m128i *)low, _mm_subs_epi16(left, right));
    _mm_storeu_si128((__m128i *)floor, _mm_subs_epu16(left, right));
    for (int i = 0; i < LANES; i++) {
        AGREE(low[i] == clamped(a[i] - b[i], -32768, 32767), "_mm_subs_epi16");
        AGREE(floor[i] == clamped((unsigned short)a[i] - (unsigned short)b[i], 0, 65535), "_mm_subs_epu16");
    }
    AGREE(_mm_extract_epi16(left, 3) == (unsigned short)a[3], "_mm_extract_epi16");
    AGREE((unsigned long long)_mm_extract_epi64(left, 0) == (unsigned long long)_mm_cvtsi128_si64(left), "_mm_extract_epi64");
    unsigned long long word = 0;
    for (int i = PAIR - 1; i >= 0; i--) {
        word = word << 16 | (unsigned short)a[i];
    }
    AGREE((unsigned)_mm_cvtsi128_si32(left) == (unsigned)word, "_mm_cvtsi128_si32");
    AGREE((unsigned long long)_mm_cvtsi128_si64(left) == word, "_mm_cvtsi128_si64");
}

static void check_pairs(const short *a, const short *b)
{
    __m64 left = _mm_set_pi16(a[3], a[2], a[1], a[0]), right = _mm_set_pi16(b[3], b[2], b[1], b[0]);
    __m64 sum = _mm_adds_pi16(left, right), difference = _mm_subs_pi16(left, right);
    AGREE(_mm_extract_pi16(left, 2) == (unsigned short)a[2], "_mm_extract_pi16");
    AGREE((short)_mm_extract_pi16(sum, 1) == clamped(a[1] + b[1], -32768, 32767), "_mm_adds_pi16");
    AGREE((short)_mm_extract_pi16(difference, 3) == clamped(a[3] - b[3], -32768, 32767), "_mm_subs_pi16");
    _mm_empty();
}

static void check_floats(float first, float last)
{
    __m128 value = _mm_set_ps(last, 0.0f, 0.0f, first);
    _mm_sfence();
    _mm_lfence();
    _mm_mfence();
    float highest;
    _MM_EXTRACT_FLOAT(highest, value, 3);
    AGREE(highest == last || last != last, "_MM_EXTRACT_FLOAT");
}

#ifdef __CPROVER__
short nondet_short(void);
float nondet_float(void);

int main(void)
{
    short a[LANES] = {nondet_short(), nondet_short(), nondet_short(), nondet_short(), nondet_short(), 0, 0, nondet_short()};
    short b[LANES] = {nondet_short(), nondet_short(), nondet_short(), nondet_short(), nondet_short(), 0, 0, nondet_short()};
    check_lanes(a, b);
    check_pairs(a, b);
    check_floats(nondet_float(), nondet_float());
    return 0;
}
#else
int main(void)
{
    static const short values[] = {-32768, -32767, -256, -1, 0, 1, 255, 32767};
    for (int i = 0; i < LANES * LANES * LANES; i++) {
        short a[LANES], b[LANES];
        for (int lane = 0; lane < LANES; lane++) {
            a[lane] = values[(i + lane) % LANES];
            b[lane] = values[(i / LANES + 3 * lane) % LANES];
        }
        check_lanes(a, b);
        check_pairs(a, b);
        check_floats((float)a[0], (float)b[0]);
    }
    return disagreements != 0;
}
#endif
