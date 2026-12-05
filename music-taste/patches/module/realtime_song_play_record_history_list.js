const createOption = require('../util/option.js')

module.exports = (query, request) => {
  const data = {
    page:
      query.page ||
      JSON.stringify({
        size: Number(query.size) || 20,
        cursor: query.cursor ?? '',
      }),
    songId: query.songId || 0,
    artistId: query.artistId || 0,
    filterStartTime: query.filterStartTime || '',
  }
  return request(
    `/api/realtime/song/play/record/history/list`,
    data,
    createOption(query, 'weapi'),
  )
}
