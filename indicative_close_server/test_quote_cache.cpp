// Offline parser/cache regression: no network sockets are opened.
#define main indicative_server_main
#include "server.cpp"
#undef main
#include <cassert>
#include <filesystem>

int main(int argc,char** argv) {
    assert(argc==2);
    std::filesystem::create_directories(argv[1]);
    setenv("INDICATIVE_STATE_DIR",argv[1],1);
    g_cm_symbol_by_token[1333]="HDFCBANK";
    g_monthly_future_symbols.insert(normalize_name("HDFCBANK"));
    FutureQuote future;future.token=123;future.symbol="NIFTY";future.expiry="31-DEC-40";
    future.has_ltp=true;future.ltp=25001.25;future.last_ltp_rx_ms=now_ms()-20000;
    g_futures[123]=future;
    std::vector<uint8_t> packet(CM_RECORD_START+CM_RECORD_SIZE,0);
    packet[CM_RECORD_COUNT_OFFSET+1]=1;
    const auto put=[&](size_t at,uint32_t value){
        for(int i=3;i>=0;--i){packet[at+i]=value&255;value>>=8;}
    };
    put(CM_RECORD_START,1333);put(CM_RECORD_START+16,83025);
    parse_cm_7208(packet.data(),packet.size());
    assert(g_cm_quotes.at(1333).ltp==830.25);
    const auto received=g_cm_quotes.at(1333).last_ltp_rx_ms;
    put(CM_RECORD_START+16,0);
    parse_cm_7208(packet.data(),packet.size());
    assert(g_cm_quotes.at(1333).ltp==830.25);
    assert(g_cm_quotes.at(1333).has_ltp);
    assert(g_cm_quotes.at(1333).last_ltp_rx_ms==received);
    assert(save_quote_cache(true));
    g_cm_quotes.clear();g_futures[123].has_ltp=false;
    load_quote_cache();
    assert(g_cm_quotes.at(1333).ltp==830.25);
    assert(g_cm_quotes.at(1333).restored);
    assert(!g_cm_quotes.at(1333).has_bid && !g_cm_quotes.at(1333).has_ask);
    assert(g_cm_quotes.at(1333).last_ltp_rx_ms==received);
    assert(g_futures.at(123).restored && g_futures.at(123).ltp==25001.25);
    std::ostringstream metadata;
    append_ltp_metadata(metadata,830.25,true,received,true);
    assert(metadata.str().find("LAST_KNOWN")!=std::string::npos);
    g_cm_quotes.clear();g_futures[123].has_ltp=false;
    g_cm_symbol_by_token[1333]="OTHER";g_futures[123].expiry="24-DEC-40";
    load_quote_cache();
    assert(g_cm_quotes.empty() && !g_futures[123].has_ltp);
    // Reject non-prices, missing times, and unknown tokens.
    g_cm_symbol_by_token[1333]="HDFCBANK";
    std::ofstream bad(quote_cache_path(),std::ios::trunc);
    bad<<"kind,token,symbol,expiry,ltp,received_ms\n"
       <<"C,1333,HDFCBANK,,0,1\n"
       <<"C,1333,HDFCBANK,,nan,1\n"
       <<"C,1333,HDFCBANK,,100,0\n"
       <<"C,9999,HDFCBANK,,100,1\n";bad.close();
    load_quote_cache();assert(g_cm_quotes.empty());
    std::ofstream legacy(quote_cache_path(),std::ios::trunc);
    legacy<<"kind,token,symbol,expiry,ltp,received_ms\nC,1333,HDFCBANK,,500,\n";legacy.close();
    load_quote_cache();
    assert(g_cm_quotes.at(1333).ltp==500 && g_cm_quotes.at(1333).last_ltp_rx_ms==0);
    std::ostringstream unknown_metadata;
    append_ltp_metadata(unknown_metadata,500,true,0,true);
    assert(unknown_metadata.str().find("LAST_KNOWN")!=std::string::npos);
    assert(unknown_metadata.str().find("\"last_ltp_received_ms\":null")!=std::string::npos);
    assert(save_quote_cache(true));g_cm_quotes.clear();load_quote_cache();
    assert(g_cm_quotes.at(1333).ltp==500 && g_cm_quotes.at(1333).last_ltp_rx_ms==0);
    std::cout<<"PASS: cash zero protection, atomic cache round trip, original timestamps, last-known metadata, contract identity and invalid-row rejection\n";
}
