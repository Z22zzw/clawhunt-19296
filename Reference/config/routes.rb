Rails.application.routes.draw do
  root 'desk#index'
  get 'data', to: 'desk#data'
  post 'shops/:shop/:sku/dispatch',to:'desk#dispatch_stock',as: :send_stock
  get 'ledger',to:'desk#ledger'
  post 'transfers/:ticket/receive',to:'desk#receive',as: :receipt

end
